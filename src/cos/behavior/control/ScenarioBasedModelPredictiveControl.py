#!/usr/bin/python
# Filename: ScenarioBasedModelPredictiveControl.py
# Description: Scenario-based MPC collision avoidance (Johansen et al., 2016): chooses a course offset and a speed factor

from cos.behavior.control.CollisionAvoidanceBehavior import CollisionAvoidanceBehavior

from collections import namedtuple
from math import atan2, hypot

import numpy as np

# Frame: metres, x east, y south. Angles atan2(y, x) grow clockwise, so a positive offset or bearing is to
# starboard (as TargetResolver.bearing). Velocities are metres per second.

DEFAULTS	= {
	'range'				: 2000.0,	# Metres; targets considered
	'horizon'			: 120.0,	# Seconds predicted
	'dt'				: 5.0,		# Seconds per prediction step
	'replan'			: 5.0,		# Simulated seconds between plans; read by the caller
	'd_safe'			: 300.0,	# Metres; collision cost below this, and the risk of collision
	'd_close'			: 150.0,	# Metres; close quarters
	'standon_time'		: 60.0,		# Seconds; a stand-on vessel keeps course and speed until close quarters are this near (Rule 17(a)(ii), (b))
	'headon_sector'		: 13.0,		# Degrees (Rule 14)
	'offsets'			: [-90, -60, -45, -30, -15, 0, 15, 30, 45, 60, 90],	# Degrees, positive to starboard
	'factors'			: [0.0, 0.5, 1.0],
	'w_coll'			: 1000.0,
	'w_close'			: 200.0,	# Close quarters, whenever they come: outweighs the COLREG penalties (Rule 2(b))
	'w_colregs'			: 50.0,
	'w_standon'			: 20.0,
	'w_chi'				: 1.5,
	'w_u'				: 10.0,
	'w_change'			: 5.0,
	'land_check_every'	: 1,		# Prediction steps between navigable-water checks
	'turn_dynamics'		: True,		# Predict turns and speed changes with the ship's limits; False: instant
	'overtaking'		: True,		# Rule 13 roles (overtaking, overtaken); False: no COLREG role, collision costs only
	'head_on'			: True,		# Rule 14 give-way role; False: as above
	'give_way'			: True,		# Rule 15 give-way role (crossing, target to starboard); False: as above
}

SWITCHES	= ( 'turn_dynamics', 'overtaking', 'head_on', 'give_way' )

ABAFT		= np.radians(112.5)		# 22.5 degrees abaft the beam (Rule 13(b))
MIN_SPEED	= 0.1					# m/s; a slower target is a fixed obstacle with no COLREG role

GIVE_WAY	= 'give-way'			# Rules 14, 15: keep out of the way, not by turning to port
OVERTAKING	= 'overtaking'			# Rule 13: keep out of the way, either side
STAND_ON	= 'stand-on'			# Rules 15, 17: keep course and speed; acting, not to port (17(c))
OVERTAKEN	= 'overtaken'			# Rules 13, 17: keep course and speed

Plan		= namedtuple( 'Plan', 'offset factor cost risk' )


def wrap(a):
	""" Angle in radians, wrapped to [-pi, pi)
	"""
	return (a + np.pi) % (2*np.pi) - np.pi


class Limits:
	def __init__(self, yaw_rate=np.radians(3.0), momentum=0.0, tick=1.0):
		""" Own ship's response to a command, as the simulator applies it
		Arguments
			yaw_rate -- Largest rate of turn, rad/s
			momentum -- Share of the last velocity kept each tick (VesselManeuvers.apply_momentum)
			tick -- Simulated seconds per tick
		"""
		self.yaw_rate	= float(yaw_rate)
		self.momentum	= float(momentum)
		self.tick		= float(tick)
		return


class ScenarioBasedModelPredictiveControl:
	def __init__(self, params:dict=None):
		""" Constructor
		Arguments
			params -- Settings overriding DEFAULTS
		"""
		p			= dict( DEFAULTS )
		p.update( params or {} )
		unknown		= set( p ) - set( DEFAULTS )
		if unknown:
			raise ValueError( f'ScenarioBasedModelPredictiveControl: unknown settings {sorted(unknown)}' )

		self.range		= float( p['range'] )
		self.dt			= float( p['dt'] )
		self.steps		= max( 1, int(round(float(p['horizon']) / self.dt)) )
		self.times		= self.dt * np.arange( 1, self.steps+1 )
		self.replan		= float( p['replan'] )
		self.d_safe		= float( p['d_safe'] )
		self.d_close	= float( p['d_close'] )
		self.standon	= float( p['standon_time'] )
		self.headon		= np.radians( float(p['headon_sector']) )
		self.w_coll		= float( p['w_coll'] )
		self.w_close	= float( p['w_close'] )
		self.w_colregs	= float( p['w_colregs'] )
		self.w_standon	= float( p['w_standon'] )
		self.w_chi		= float( p['w_chi'] )
		self.w_u		= float( p['w_u'] )
		self.w_change	= float( p['w_change'] )
		self.land_every	= max( 1, int(p['land_check_every']) )

		for key in SWITCHES:
			if not isinstance( p[key], bool ):
				raise ValueError( f'ScenarioBasedModelPredictiveControl: {key} must be true or false, not {p[key]!r}' )
		self.turn_dynamics	= p['turn_dynamics']
		self.overtaking		= p['overtaking']
		self.head_on		= p['head_on']
		self.give_way		= p['give_way']

		offsets		= np.radians( np.asarray(p['offsets'], dtype=float) )
		factors		= np.asarray( p['factors'], dtype=float )
		if not (np.any(offsets == 0.0) and np.any(factors == 1.0)):
			raise ValueError( 'ScenarioBasedModelPredictiveControl: offsets must include 0 and factors 1, the nominal command' )

		grid			= np.meshgrid( offsets, factors, indexing='ij' )
		self.offset		= grid[0].ravel()		# One entry per candidate
		self.factor		= grid[1].ravel()
		self.nominal	= int( np.flatnonzero((self.offset == 0.0) & (self.factor == 1.0))[0] )
		self.roles		= {}		# Target key -> role, from the plan its risk began in until it ends
		return

	@staticmethod
	def bearing(position, heading:float, target)->float:
		""" Bearing of a target relative to a heading, radians, positive to starboard
		Arguments
			position -- Own position (x, y)
			heading -- Own heading, radians in the simulator frame
			target -- Target position (x, y)
		"""
		return float( wrap(atan2(target[1]-position[1], target[0]-position[0]) - heading) )

	def role(self, position, heading:float, velocity, target, tvelocity):
		""" Own ship's COLREG role towards a target, from the geometry now; None when it has none
		Arguments
			position, heading, velocity -- Own ship
			target, tvelocity -- Target position and velocity
		"""
		if hypot( tvelocity[0], tvelocity[1] ) < MIN_SPEED:
			return None

		theading	= atan2( tvelocity[1], tvelocity[0] )
		beta		= self.bearing( position, heading, target )			# Target seen from own ship
		alpha		= self.bearing( target, theading, position )		# Own ship seen from the target
		closing		= np.dot( np.subtract(target, position), np.subtract(tvelocity, velocity) ) < 0.0

		if abs(alpha) > ABAFT:					# Own ship comes up from abaft the target's beam
			return OVERTAKING if (closing and self.overtaking) else None
		if abs(beta) > ABAFT:					# The target comes up from abaft own ship's beam
			return OVERTAKEN if (closing and self.overtaking) else None
		if (abs(beta) < self.headon) and (abs(wrap(theading - heading - np.pi)) < self.headon):
			return GIVE_WAY if self.head_on else None		# Head-on (Rule 14)
		if beta >= 0.0:							# Crossing (Rule 15)
			return GIVE_WAY if self.give_way else None
		return STAND_ON

	def predict_own(self, position, velocity, chi_nominal:float, u_nominal:float, limits:Limits):
		""" Own ship's track for every candidate, shape (candidates, steps, 2)
		Arguments
			position, velocity -- Own ship now
			chi_nominal, u_nominal -- Course (radians) and speed (m/s) the path asks for
			limits -- Own ship's response
		"""
		k		= len( self.offset )
		u0		= hypot( velocity[0], velocity[1] )
		psi		= np.full( k, atan2(velocity[1], velocity[0]) if u0 >= MIN_SPEED else chi_nominal )
		u		= np.full( k, u0 )
		x		= np.full( k, float(position[0]) )
		y		= np.full( k, float(position[1]) )

		psi_cmd	= chi_nominal + self.offset
		u_cmd	= u_nominal * self.factor
		lag		= limits.momentum ** (self.dt / limits.tick)		# Momentum compounded over one step
		turn	= limits.yaw_rate * self.dt
		if not self.turn_dynamics:			# The commanded course and speed hold from the first step
			lag, turn	= 0.0, np.inf

		track	= np.empty( (k, self.steps, 2) )
		for n in range( self.steps ):
			psi		= psi + np.clip( wrap(psi_cmd - psi) * (1.0 - lag), -turn, turn )
			u		= u_cmd + (u - u_cmd) * lag
			x		= x + u * np.cos(psi) * self.dt
			y		= y + u * np.sin(psi) * self.dt
			track[:, n, 0]	= x
			track[:, n, 1]	= y
		return track

	def predict_targets(self, targets):
		""" Constant-velocity tracks of the targets, shape (targets, steps, 2)
		"""
		return np.stack( [p + v * self.times[:, None] for p, v in targets] )

	def get_optimal_control(self, own, chi_nominal:float, u_nominal:float, targets, limits:Limits=None, previous=None, blocked=None)->Plan:
		""" Chooses the course offset and speed factor of least cost
		Arguments
			own -- Own ship (position, velocity)
			chi_nominal -- Course the path asks for, radians
			u_nominal -- Speed the path asks for, m/s
			targets -- [(position, velocity[, key])] of the other vessels; a target with a key keeps the role it
				had when its risk of collision began until the risk ends, as Rules 13-17 assign it
			limits -- Own ship's response; Limits() when None
			previous -- Last decision (offset, factor), for the cost of changing it
			blocked -- Callback (x, y) -> True where own ship cannot go (land, no-entry)
		Returns
			Plan(offset radians, factor, cost, risk); offset 0 and factor 1 hold the nominal command
		"""
		limits		= limits or Limits()
		position	= np.asarray( own[0], dtype=float )[:2]
		velocity	= np.asarray( own[1], dtype=float )[:2]
		targets		= [ (np.asarray(t[0], dtype=float)[:2], np.asarray(t[1], dtype=float)[:2], t[2] if len(t) > 2 else None)
						for t in targets ]
		targets		= [ t for t in targets if hypot(*(t[0] - position)) <= self.range ]
		if not targets:
			self.roles	= {}
			return Plan( 0.0, 1.0, 0.0, False )

		track		= self.predict_own( position, velocity, chi_nominal, u_nominal, limits )
		ttracks		= self.predict_targets( [t[:2] for t in targets] )
		dist		= np.linalg.norm( track[:, None, :, :] - ttracks[None, :, :, :], axis=-1 )	# (candidates, targets, steps)
		nominal_min	= dist[self.nominal].min( axis=1 )
		risky		= nominal_min < self.d_safe
		if not risky.any():
			self.roles	= {}
			return Plan( 0.0, 1.0, 0.0, False )

		heading		= atan2( velocity[1], velocity[0] ) if hypot(*velocity) >= MIN_SPEED else chi_nominal
		roles		= []
		latched		= {}
		for (p, v, key), r in zip( targets, risky ):
			role	= self.roles[key] if key in self.roles else self.role( position, heading, velocity, p, v )
			if r and (key is not None):
				latched[key]	= role
			roles.append( role )
		self.roles	= latched

		# A stand-on vessel keeps course and speed while the other can still act, that is until close quarters on
		# her own track are standon_time away. Until then she counts only what comes within standon_time, and only
		# close quarters, against a target she stands on for
		close		= dist[self.nominal] < self.d_close
		close_at	= np.where( close.any(axis=1), self.times[close.argmax(axis=1)], np.inf )
		standing	= np.array( [ (r in (STAND_ON, OVERTAKEN)) and (c > self.standon) for r, c in zip(roles, close_at) ] )
		later		= standing[:, None] & (self.times[None, :] > self.standon)		# (targets, steps) disregarded
		seen		= np.where( later[None, :, :], np.inf, dist )
		safe		= np.where( standing, self.d_close, self.d_safe )
		closeness	= np.clip( (safe[None, :, None] - seen) / safe[None, :, None], 0.0, None ) ** 2
		collision	= ( self.w_coll / self.times[None, None, :] * closeness ).max( axis=(1, 2) )

		# Close quarters are not discounted by time: a collision far ahead must not be cheaper than breaking a rule
		nearest		= seen.min( axis=(1, 2) )
		collision	+= self.w_close * np.clip( (self.d_close - nearest) / self.d_close, 0.0, None ) ** 2

		colregs		= np.zeros( len(self.offset) )
		for n, r in enumerate( roles ):
			if not risky[n]:
				continue
			if standing[n]:
				colregs	+= self.w_standon * ( self.offset**2 + (1.0 - self.factor)**2 )
			elif r in (GIVE_WAY, STAND_ON):		# Rules 14, 15; acting under Rule 17(c)
				colregs	+= self.w_colregs * np.where( self.offset < 0.0, -self.offset, 0.0 )

		last		= previous if previous is not None else (0.0, 1.0)
		manoeuvre	= self.w_chi * self.offset**2 + self.w_u * (1.0 - self.factor)**2
		change		= self.w_change * ( (self.offset - last[0])**2 + (self.factor - last[1])**2 )
		cost		= collision + colregs + manoeuvre + change

		for k in np.argsort( cost, kind='stable' ):
			if (blocked is None) or not self.aground( track[k], blocked ):
				return Plan( float(self.offset[k]), float(self.factor[k]), float(cost[k]), True )

		return Plan( 0.0, 0.0, float('inf'), True )		# Nowhere to go: stop

	def aground(self, track, blocked)->bool:
		""" Whether a predicted track enters water own ship cannot use
		Arguments
			track -- Positions, shape (steps, 2)
			blocked -- Callback (x, y) -> bool
		"""
		points	= track[self.land_every-1::self.land_every]
		return any( blocked(float(x), float(y)) for x, y in points )


class ScenarioBasedModelPredictiveControlBehavior(CollisionAvoidanceBehavior):
	def __init__(self, ctxt, config):
		""" Constructor; the controller is built from the configuration's colav settings
		Arguments
			ctxt -- Simulation context
			config -- Configuration attributes
		"""
		CollisionAvoidanceBehavior.__init__(self, ctxt, config)
		self.controller		= ScenarioBasedModelPredictiveControl( (config or {}).get('colav') )
		return


if __name__ == "__main__":
	test = ScenarioBasedModelPredictiveControl()
