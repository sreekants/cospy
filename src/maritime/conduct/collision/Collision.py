#!/usr/bin/python
# Filename: Collision.py
# Description: Implementation of the Collision class

from maritime.core import situation
from maritime.core.situation.MaritimeConductSituation import MaritimeConductSituation
from cos.core.kernel.Context import Context
from cos.core.kernel.Object import TERM_WRITE
from cos.model.rule.Situation import Situation as RuleSituation
from cos.model.rule.Context import Context as RuleContext
from maritime.core.situation.Types import Encounter as EncounterType
from cos.core.utilities.ArgList import ArgList
from cos.model.situation.EpisodeWatcher import EpisodeWatcher, epoch_of
from cos.math.geometry.Hull import Hull

# interest, track and collision are multipliers of hull size: a pair is of interest, tracked or in
# collision while their footprints (length x beam on the heading), each scaled by that multiplier
# about its own centre, overlap. collision=1 is the hulls touching.

class Collision(MaritimeConductSituation):
	watcher		= None		# Set up in setup()

	def __init__(self):
		""" Constructor
		Arguments
			"""
		MaritimeConductSituation.__init__( self )
		return

	def on_start(self, ctxt:Context, config):
		""" Callback for simulation startup
		Arguments
			ctxt -- Simulation context
			config -- Configuration attributes
		"""
		self.setup(ctxt, config)
		return

	def evaluate(self, ctxt:Context, rule_ctxt:RuleContext):
		""" Evaluates the expression
		Arguments
			ctxt -- Simulation context
			rule_ctxt -- Rule context
		"""
		# Footprints of this pass, once per vessel. Scaled footprints can only overlap when the centres
		# are within interest x the two largest reaches, so that bounds the centre-distance pre-check.
		self.hulls	= {}
		reach		= max( [ self.hull(v).reach for v in list(rule_ctxt.subjects) + list(rule_ctxt.vessels) ] or [0.0] )
		centres		= 2.0 * self.interest * reach

		self.for_each_in_range( ctxt, rule_ctxt,
				centres,
				rule_ctxt.subjects,
				rule_ctxt.vessels,
				self.on_monitor_vessel )

		self.for_each_in_range( ctxt, rule_ctxt,
				centres,
				rule_ctxt.subjects,
				rule_ctxt.bodies,
				self.on_monitor_obstacle )

		if self.watcher is not None:
			self.context	= ctxt
			self.watcher.lapse( ctxt.sim.tickcount() )		# Pairs gone out of the range of interest
		return

	def setup(self, ctxt:Context, config):
		""" Sets up the parameters of the situations
		Arguments
			ctxt -- Simulation context
			config -- Configuration attributes
		"""
		args					= ArgList(config['arg'])

		# Multipliers of hull size (see the note at the top of this file)
		self.interest	= args.ToFloat('interest')	# Scale of interest
		self.track		= args.ToFloat('track')		# Scale at which an approach is tracked (greater than collision)
		self.collision	= args.ToFloat('collision')	# Scale at collision; 1 is the hulls touching

		# Touching scale per pair while within the tracking scale; its peak is the closest approach
		self.watcher	= EpisodeWatcher( self.track, self.on_epoch, span=epoch_of(args), below=True )
		self.contacts	= set()		# Pairs in contact, so a collision is recorded once per contact
		self.hulls		= {}
		self.context	= None
		return

	def hull(self, vessel)->Hull:
		""" The footprint of a vessel in this pass
		Arguments
			vessel -- Vessel
		"""
		key		= id( vessel )
		h		= self.hulls.get( key )
		if h is None:
			h	= self.hulls[key]	= Hull.of( vessel )
		return h

	def on_monitor_vessel(self, ctxt:Context, rule_ctxt:RuleContext, info, arg ):
		""" Event handler to evaluate vessel collision
		Arguments
			ctxt -- Simulation context
			rule_ctxt -- Rule context
			info -- String of name-value pair attributes
			arg -- Opaque argument passed to the callback
		"""
		lhs			= info[0]	# First vessel
		rhs			= info[1]	# Second vessel
		distance	= info[2]	# Distance between their centres

		hl, hr		= self.hull( lhs ), self.hull( rhs )
		scale		= hl.touch_scale( hr )
		if scale > self.interest:
			return

		key			= (lhs.vid, rhs.vid)
		if self.watcher is not None:
			self.context	= ctxt
			self.watcher.observe( key, scale, ctxt.sim.tickcount(), (lhs, rhs, hl, hr) )

		# One record per contact, at first touch; the pair must part before another is recorded
		if scale <= self.collision:
			if key not in self.contacts:
				self.contacts.add( key )
				ctxt.sim.data.push(f'fact_collision', (lhs.recid, rhs.recid, ctxt.sim.seconds(), round(distance, 4)))
		else:
			self.contacts.discard( key )

		return

	def on_epoch(self, epoch):
		""" Regulates and records the closest approach of an epoch within the tracking scale
		Arguments
			epoch -- Ended epoch; its peak is the smallest touching scale, its detail the pair and their
				footprints at that moment
		"""
		ctxt				= self.context
		lhs, rhs, hl, hr	= epoch.detail
		clearance			= hl.clearance( hr )		# Metres of open water between the hulls

		self.regulate( ctxt, lhs, "vessel.approach", (EncounterType.CPA, lhs, rhs, clearance) )
		ctxt.sim.data.push(f'fact_approach', (lhs.recid, rhs.recid, epoch.peak_at * ctxt.sim.clock.step, round(clearance, 4)))
		return

	def on_term(self, ctxt:Context, runlevel):
		""" Regulates and records the approaches still open, before the DataManager writes out
		Arguments
			ctxt -- Simulation context
			runlevel -- Termination run level; this acts at TERM_WRITE
		"""
		if runlevel != TERM_WRITE:
			return

		if self.watcher is not None:
			self.context	= ctxt
			self.watcher.flush( ctxt.sim.tickcount() )
		return

	def on_monitor_obstacle(self, ctxt:Context, rule_ctxt:RuleContext, info, arg ):
		""" Event handler to evaluate obstacle collision
		Arguments
			ctxt -- Simulation context
			rule_ctxt -- Rule context
			info -- String of name-value pair attributes
			arg -- Opaque argument passed to the callback
		"""
		lhs		= info[0]
		rhs		= info[1]

		# print( f'COLLISION! {lhs.config["name"]} and {rhs.config["name"]} at distance {info[2]:0.2}')
		return


if __name__ == "__main__":
	test = Collision("XXX")


