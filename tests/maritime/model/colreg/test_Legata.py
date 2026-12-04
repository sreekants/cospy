#!/usr/bin/python
# Filename: test_Legata.py
# Description: Test cases for legata operators and clause structure, evaluated through the real resolver (COS.022)

import os, tempfile, unittest

from tests.maritime.model.colreg.colreg_harness import Vessel, Situation, Ctxt, Resolver, Automata, RuleContext, Intent
from maritime.regulation.colreg.API import API


def compile(text:str)->Automata:
	""" Automata for a probe file
	Arguments
		text -- Legata source
	"""
	f		= tempfile.NamedTemporaryFile( 'w', suffix='.legata', delete=False )
	f.write( text )
	f.close()
	try:
		automata	= Automata( None )
		automata.load( f.name )
	finally:
		os.unlink( f.name )
	return automata


def probe(condition, exclude=None, assure="OS.Intent has 'Never.Set'")->str:
	""" Legata source of a probe clause
	Arguments
		condition -- Legata condition
		exclude -- Legata exclusion, or None
		assure -- Legata assurance
	"""
	block	= f"\n        exclude: {{ : {exclude} }}" if exclude else ''
	return (f"define:{{ OS: OwnShip, TS: TargetShip }}\nclause['PROBE']:{{\n    :{{\n"
			f"        condition: {{ : {condition} }}{block}\n        assure: {{ : {assure} }}\n    }}\n}}\n")


def judge(condition, intents=(), exclude=None, assure="OS.Intent has 'Never.Set'")->bool:
	""" Whether a probe clause with this condition is violated; its assurance never holds by default
	Arguments
		condition -- Legata condition, own ship eastbound at 1 m/s with the target 500 m ahead
		intents -- Intents own ship declares
		exclude -- Legata exclusion, or None
		assure -- Legata assurance
	"""
	own, target	= Vessel( 'OS', (0.0, 0.0), (1.0, 0.0) ), Vessel( 'TS', (500.0, 0.0), (-1.0, 0.0) )
	for intent in intents:
		own.intent.set( intent )

	ctxt		= Ctxt()
	resolver	= Resolver()
	resolver.init( ctxt, '$(CONFIG)/legata.yaml' )
	automata	= compile( probe(condition, exclude, assure) )

	rule_ctxt	= RuleContext( ctxt, resolver, None, [own, target], None )
	rule_ctxt.situation	= Situation( own, target )
	resolver.reset( ctxt, rule_ctxt )
	return bool( automata.evaluate(rule_ctxt).error )


class OperatorTestCase(unittest.TestCase):
	def test_in_matches_a_scalar_against_an_array(self):
		self.assertTrue( judge("(OS, TS).Position in ['Position.Port', 'Position.Ahead']") )
		self.assertFalse( judge("(OS, TS).Position in ['Position.Astern']") )

	def test_not_in_is_the_complement(self):
		self.assertTrue( judge("(OS, TS).Position not in ['Position.Astern']") )
		self.assertFalse( judge("(OS, TS).Position not in ['Position.Ahead']") )

	def test_has_matches_an_intent_with_wildcards(self):
		self.assertTrue( judge("OS.Intent has 'Manouever.CollisionAvoidance.*'", ['Manouever.CollisionAvoidance.Decelerate']) )
		self.assertTrue( judge("OS.Intent has 'Manouever.CollisionAvoidance.Decelerate'", ['Manouever.CollisionAvoidance.Decelerate']) )
		self.assertFalse( judge("OS.Intent has 'Manouever.CollisionAvoidance.*'") )

	def test_in_matches_an_intent_set_against_an_array(self):
		self.assertTrue( judge("OS.Intent in ['Alert.*', 'Sound.Foghorn']", ['Sound.Foghorn']) )
		self.assertFalse( judge("OS.Intent not in ['*Anchoring*']", ['Operation.Anchoring']) )

	def test_array_elements_may_be_constants(self):
		self.assertTrue( judge("OS.Type in [Vessel.Type.Sailing, Vessel.Type.PowerDriven]") )


class StructureTestCase(unittest.TestCase):
	TRUE, FALSE	= "((OS, TS).Distance > 0)", "((OS, TS).Distance < 0)"

	def test_and_needs_every_term(self):
		self.assertTrue( judge(f"{self.TRUE} and {self.TRUE}") )
		self.assertFalse( judge(f"{self.TRUE} and {self.FALSE}") )
		self.assertFalse( judge(f"{self.FALSE} and {self.TRUE}") )

	def test_or_needs_any_term(self):
		self.assertTrue( judge(f"{self.FALSE} or {self.TRUE}") )
		self.assertFalse( judge(f"{self.FALSE} or {self.FALSE}") )

	def test_nested_terms(self):
		self.assertTrue( judge(f"{self.TRUE} and ({self.FALSE} or {self.TRUE})") )
		self.assertFalse( judge(f"{self.TRUE} and ({self.FALSE} or {self.FALSE})") )

	def test_an_exclusion_that_holds_takes_the_clause_out_of_scope(self):
		self.assertFalse( judge(self.TRUE, exclude=self.TRUE) )
		self.assertTrue( judge(self.TRUE, exclude=self.FALSE) )


class FunctionTestCase(unittest.TestCase):
	def test_unit_functions_convert_to_metres_and_metres_per_second(self):
		self.assertTrue( judge("OS.Velocity < knot(2)") )					# 1 m/s < 1.03 m/s
		self.assertFalse( judge("OS.Velocity < knot(1)") )
		self.assertTrue( judge("(OS, TS).Distance > miles(0.2)") )			# 500 m > 370 m
		self.assertFalse( judge("(OS, TS).Distance > miles(0.3)") )
		self.assertTrue( judge("(OS, TS).Distance < meters(501)") )
		self.assertTrue( judge("OS.Velocity < kmph(4)") )

	def test_math_functions_take_resolved_operands(self):
		self.assertTrue( judge("abs(OS.Velocity) > 0.5") )
		self.assertFalse( judge("abs(OS.Velocity) > 1.5") )

	def test_a_range_holds_values_between_its_bounds(self):
		self.assertTrue( judge("OS.Velocity in range(0, 2)") )
		self.assertFalse( judge("OS.Velocity in range(2, 3)") )
		self.assertFalse( judge("OS.Velocity in range(0, 0.5)") )

	def test_both_bounds_of_a_range_are_inclusive(self):
		self.assertTrue( judge("OS.Velocity in range(1, 2)") )
		self.assertTrue( judge("OS.Velocity in range(0, 1)") )

	def test_a_range_may_be_written_in_units(self):
		self.assertTrue( judge("(OS, TS).Distance in range(meters(400), miles(1))") )
		self.assertFalse( judge("(OS, TS).Distance in range(miles(1), miles(2))") )


class ActionTestCase(unittest.TestCase):
	def test_an_api_call_in_an_assurance_succeeds(self):
		own, target	= Vessel( 'OS', (0.0, 0.0), (1.0, 0.0) ), Vessel( 'TS', (500.0, 0.0), (-1.0, 0.0) )
		own.mode	= Intent()
		ctxt		= Ctxt()
		resolver	= Resolver()
		resolver.init( ctxt, '$(CONFIG)/legata.yaml' )
		automata	= compile( probe("(OS, TS).Distance > 0", assure="add('COLREG.SafeSpeed')") )
		rule_ctxt	= RuleContext( ctxt, resolver, None, [own, target], API() )
		rule_ctxt.situation	= Situation( own, target )
		resolver.reset( ctxt, rule_ctxt )
		self.assertFalse( automata.evaluate(rule_ctxt).error )


class CommandTestCase(unittest.TestCase):
	TRUE	= "(OS, TS).Distance > 0"

	def test_fail_fails_the_assurance(self):
		self.assertTrue( judge(self.TRUE, assure='fail') )

	def test_continue_passes_the_assurance(self):
		self.assertFalse( judge(self.TRUE, assure='continue') )

	def test_commands_that_would_pass_silently_are_refused_when_compiled(self):
		nested	= "{ condition: { : OS.Velocity > 0 } assure: { : OS.Velocity < 0 } }"
		for assure in ('clear', 'abort', "apply 'COLREG.Rule13.*'", nested):
			with self.subTest( assure=assure ), self.assertRaises( SystemExit ):
				compile( probe(self.TRUE, assure=assure) )


if __name__ == '__main__':
	unittest.main()
