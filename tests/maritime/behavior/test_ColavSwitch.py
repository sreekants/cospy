#!/usr/bin/python
# Filename: test_ColavSwitch.py
# Description: Test cases for colav.enabled, the ship model's switch for the SB-MPC pipeline step

from cos.behavior.motion.VesselModel import VesselModel
from maritime.behavior.vessels.PlannedVesselBehavior import PlannedVesselBehavior
from maritime.behavior.vessels.VesselManeuvers import VesselManeuvers
from maritime.behavior.vessels.VesselPipeline import VesselPipeline

from types import SimpleNamespace as NS
import unittest
import numpy as np
import yaml

NOMINAL	= np.array( (0.0, -5.0, 0.0) )		# North: y runs south

def ship(colav=None):
	""" A ship model with the given colav section, loaded as from its yaml file
	"""
	config	= {
		'hydrodynamics'		: dict( north=0, east=0, yaw=0, yaw_ref=0, speed=0, speed_ref=0, yaw_rate=0, dt=0.1 ),
		'physics'			: dict( mass=75000, linear_damping_coeff=1.0, length=294, width=32.3, momentum=0.92, draft=12.8 ),
		'maneuverability'	: dict( max_yaw_rate=10.0 ) }
	if colav is not None:
		config['colav']	= colav
	model	= VesselModel()
	model.load( yaml.safe_dump(config) )
	return model

class Target:		# Hashable, as a vessel is: the solver keys its roles on it
	location	= np.array( (0.0, -900.0, 0.0) )
	velocity	= np.array( (0.0, 5.0, 0.0) )

class ColavSwitchTestCase(unittest.TestCase):
	def behaviour(self, colav):
		""" Own ship heading north with a reciprocal target 900 m ahead
		"""
		rect	= NS( center=(0, 0), move=lambda dx, dy: None )
		return NS(	vehicle=NS( model=ship(colav), status=None ),
					map=NS( get_nearest=lambda v, r: [(900.0, Target())], in_noentry=lambda r: False ),
					clock=NS( seconds=0.0 ), x=np.zeros(3), dx=NOMINAL.copy(), rect=rect, seconds=lambda w: 1.0 )

	def step(self, b):
		world	= NS( scales=NS(pace=1.0), has_collision=lambda r: False )
		return VesselManeuvers.collision_avoidance_spmpc( b, world, None, NOMINAL )

	def test_engaged_alters_to_starboard(self):
		for colav in ( {'enabled': True}, {} ):		# On is the default
			dx	= self.step( self.behaviour(colav) )
			self.assertGreater( dx[0], 0.5 )		# East of north

	def test_disengaged_keeps_the_nominal_command(self):
		b	= self.behaviour( {'enabled': False} )
		np.testing.assert_array_equal( self.step(b), NOMINAL )
		self.assertFalse( hasattr(b, 'colav') )		# No solver built

	def test_enabled_is_not_passed_to_the_solver(self):
		model	= ship( {'enabled': True, 'range': 5000} )
		self.assertEqual( model.colav, {'range': 5000} )
		self.assertIs( model.colav_enabled, True )

	def test_only_true_or_false(self):
		for value in ( 'maybe', 'false', 1, 0, None ):
			with self.assertRaises( ValueError ):
				ship( {'enabled': value} )

	def test_no_colav_section(self):
		model	= ship()
		self.assertIsNone( model.colav )
		self.assertIs( model.colav_enabled, False )

	def test_pipeline_accepts_a_disengaged_model(self):
		b	= object.__new__( PlannedVesselBehavior )
		ops	= { 'ops': ['collision_avoidance.spmpc', 'apply_momentum'] }
		VesselPipeline.configure( None, b, ops, 'x.yaml', ship({'enabled': False}) )
		self.assertEqual( len(b.ops), 2 )
		with self.assertRaises( ValueError ):
			VesselPipeline.configure( None, b, ops, 'x.yaml', ship() )


if __name__ == '__main__':
	unittest.main()
