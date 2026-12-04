#!/usr/bin/python
# Filename: test_Rule35.py
# Description: Test cases for COLREG Rule 35, sound signals in restricted visibility (COS.022)

import unittest

from tests.maritime.model.colreg.colreg_harness import Vessel, Situation, Type, Status, Operation, judge

FOG, CLEAR	= 1.0, 10.0		# Visibility, nautical miles


ONE, TWO, THREE	= 'Sound.Foghorn.Prolonged.1x', 'Sound.Foghorn.Prolonged.2x', 'Sound.Foghorn.Prolonged.Short.2x'


def vessel(velocity=(5.0, 0.0), signal=None, **kwargs):
	own	= Vessel( 'OS', (0.0, 0.0), velocity, **kwargs )
	own.signal.set( signal ) if signal else None
	return Situation( own, None )


class Rule35TestCase(unittest.TestCase):
	def test_making_way_in_fog_without_a_signal_violates_a(self):
		self.assertEqual( judge('Rule35', vessel(), FOG), ['COLREG.Rule35.a'] )

	def test_sounding_the_fog_signal_complies(self):
		self.assertEqual( judge('Rule35', vessel(signal=ONE), FOG), [] )

	def test_each_paragraph_needs_its_own_signal(self):
		stopped	= (0.0, 0.0)
		self.assertEqual( judge('Rule35', vessel(signal=TWO), FOG), ['COLREG.Rule35.a'] )
		self.assertEqual( judge('Rule35', vessel(velocity=stopped, signal=TWO), FOG), [] )
		self.assertEqual( judge('Rule35', vessel(velocity=stopped, signal=ONE), FOG), ['COLREG.Rule35.b'] )
		self.assertEqual( judge('Rule35', vessel(type=Type.SAILING, signal=THREE), FOG), [] )
		self.assertEqual( judge('Rule35', vessel(type=Type.SAILING, signal=ONE), FOG), ['COLREG.Rule35.c'] )
		self.assertEqual( judge('Rule35', vessel(operation=Operation.FISHING, signal=ONE), FOG), ['COLREG.Rule35.c'] )

	def test_a_vessel_towing_or_pushing_sounds_c(self):
		for operation in (Operation.TOWING, Operation.PUSHING):
			with self.subTest( operation=operation ):
				self.assertEqual( judge('Rule35', vessel(operation=operation, signal=ONE), FOG), ['COLREG.Rule35.c'] )
				self.assertEqual( judge('Rule35', vessel(operation=operation, signal=THREE), FOG), [] )

	def test_good_visibility_needs_no_signal(self):
		self.assertEqual( judge('Rule35', vessel(), CLEAR), [] )

	def test_underway_but_stopped_violates_b(self):
		self.assertEqual( judge('Rule35', vessel(velocity=(0.0, 0.0)), FOG), ['COLREG.Rule35.b'] )

	def test_a_sailing_vessel_is_judged_under_c_not_a(self):
		self.assertEqual( judge('Rule35', vessel(type=Type.SAILING), FOG), ['COLREG.Rule35.c'] )

	def test_a_fishing_power_driven_vessel_is_judged_under_c_not_a(self):
		self.assertEqual( judge('Rule35', vessel(operation=Operation.FISHING), FOG), ['COLREG.Rule35.c'] )

	def test_an_anchored_vessel_is_not_judged_under_a_to_c(self):
		self.assertEqual( judge('Rule35', vessel(velocity=(0.0, 0.0), status=Status.ANCHORED), FOG), [] )

	def test_stopped_with_unknown_status_violates_b(self):
		# Status stays UNKNOWN until a vessel first weighs anchor
		self.assertEqual( judge('Rule35', vessel(velocity=(0.0, 0.0), status=Status.UNKNOWN), FOG), ['COLREG.Rule35.b'] )

	def test_a_fastened_sailing_vessel_is_not_judged(self):
		self.assertEqual( judge('Rule35', vessel(velocity=(0.0, 0.0), type=Type.SAILING, status=Status.FASTENED), FOG), [] )


	def test_a_live_vessel_is_judged_by_its_type_enum(self):
		# A built vessel's .type is its object scope; the enum is vessel_type (Vessel.__init__)
		situation	= vessel()
		situation.os.vessel_type	= situation.os.type
		situation.os.type			= 'Vessel.Type.POWER_DRIVEN'
		self.assertEqual( judge('Rule35', situation, FOG), ['COLREG.Rule35.a'] )

if __name__ == '__main__':
	unittest.main()
