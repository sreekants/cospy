#!/usr/bin/python
# Filename: test_Rule15.py
# Description: Test cases for COLREG Rule 15, crossing (COS.022)

import unittest

from tests.maritime.model.colreg.colreg_harness import Vessel, Type, Status, Operation, encounter, judge, source_module

Rule15			= source_module( 'rules.colreg.rule15.Rule15' ).Rule15
Rule13			= source_module( 'rules.colreg.rule13.Rule13' ).Rule13
EncounterWatch	= source_module( 'maritime.model.rule.EncounterWatch' ).EncounterWatch


def crossing(speed):
	""" Own ship eastbound; the other vessel on her starboard side (y grows south), northbound at 5 m/s """
	return Vessel( 'OS', (0.0, 0.0), (speed, 0.0) ), Vessel( 'TS', (1000.0, 1000.0), (0.0, -5.0) )


class Rule15TestCase(unittest.TestCase):
	def test_give_way_crossing_queued_after_cpa(self):
		# A give-way crossing is queued once past the closest approach
		situation	= encounter( Rule15(), *crossing(3.0) )
		self.assertIsNotNone( situation )
		self.assertIn( 'GiveWay', situation.maneuvers )

	def test_passing_astern_complies(self):
		self.assertEqual( judge('Rule15', encounter(Rule15(), *crossing(3.0))), [] )

	def test_crossing_ahead_violates(self):
		self.assertEqual( judge('Rule15', encounter(Rule15(), *crossing(7.0))), ['COLREG.Rule15/CrossAstern'] )

	def test_a_target_stopped_when_judged_keeps_its_course(self):
		for speed, violations in [(3.0, []), (7.0, ['COLREG.Rule15/CrossAstern'])]:
			own, target	= crossing( speed )
			situation	= encounter( Rule15(), own, target )
			target.velocity	= (0.0, 0.0)
			self.assertEqual( judge('Rule15', situation), violations )

	def test_passing_too_close_violates(self):
		self.assertIn( 'COLREG.Rule15/KeepClear', judge('Rule15', encounter(Rule15(), *crossing(5.2))) )

	def test_a_crossing_with_a_sailing_vessel_is_left_to_rule18(self):
		own, target	= crossing( 5.2 )
		target.type	= Type.SAILING
		self.assertEqual( judge('Rule15', encounter(Rule15(), own, target)), [] )

	def test_a_crossing_with_a_fishing_vessel_is_left_to_rule18(self):
		own, target	= crossing( 5.2 )
		target.operation	= Operation.FISHING
		self.assertEqual( judge('Rule15', encounter(Rule15(), own, target)), [] )

	def test_a_crossing_with_a_vessel_not_under_command_is_left_to_rule18(self):
		own, target	= crossing( 5.2 )
		target.status	= Status.NOT_UNDER_COMMAND
		self.assertEqual( judge('Rule15', encounter(Rule15(), own, target)), [] )

	def test_a_fishing_own_ship_is_not_judged(self):
		own, target	= crossing( 5.2 )
		own.operation	= Operation.FISHING
		self.assertEqual( judge('Rule15', encounter(Rule15(), own, target)), [] )

	def test_the_stand_on_vessel_is_not_judged(self):
		own, target	= crossing( 3.0 )
		self.assertIsNone( encounter(Rule15(), target, own) )

	def test_an_encounter_keeps_the_role_it_began_with(self):
		own, target	= crossing( 3.0 )
		key			= ( own.id, target.id )
		self.addCleanup( EncounterWatch.roles.pop, key, None )
		EncounterWatch.roles[key]	= 'Overtaking'
		self.assertFalse( Rule15().watch.begins(own, target) )
		EncounterWatch.roles[key]	= 'GiveWay'
		self.assertTrue( Rule15().watch.begins(own, target) )


if __name__ == '__main__':
	unittest.main()
