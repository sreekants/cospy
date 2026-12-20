#!/usr/bin/python
# Filename: test_Catalogue.py
# Description: Test cases for the Catalogue class (coslaunch -list) and ScenarioGenerator.catalogue

from cos.cluster.runtime.Catalogue import Catalogue
from cos.cluster.runtime.ScenarioGenerator import ScenarioGenerator
from cos.core.simulation.Actor import Actor
from cos.core.utilities.ArgList import ArgList

import unittest, os, sqlite3, tempfile, shutil

INI	= """[Folders]
CONFIG={root}/config

[EnvironmentVariables]
COUNTRY=aa
LOCATION=one
WEATHER=sunny
TRAFFIC=low,fleet
CASE=0
SIMULATION=$(CONFIG)/simulation/$(COUNTRY)/$(LOCATION)
MAP=$(CONFIG)/map/$(COUNTRY)/$(LOCATION)
SCENARIO=scenario-$(CASE):$(COUNTRY)/$(LOCATION)/$(WEATHER)/$(TRAFFIC)

[Actors]
Vessels=$(CONFIG)/vessel.yaml

[Environment]
Weather=$(CONFIG)/weather.yaml
"""

WEATHER	= """packages:
  modules:
     - name: Wind
       database: $(CONFIG)/weather/$(COUNTRY)/$(LOCATION)/$(WEATHER)/environment.s3db
     - name: Wave
       database: $(CONFIG)/weather/$(COUNTRY)/$(LOCATION)/$(WEATHER)/environment.s3db
     - name: Off
       enable: false
       database: $(CONFIG)/weather/$(COUNTRY)/$(LOCATION)/$(WEATHER)/absent.s3db
"""

VESSELS	= """packages:
  modules:
     - name: Ships
       args: scenario=$(TRAFFIC)
       database: $(SIMULATION)/vessel.s3db
     - name: Fleets
       args: scenario=$(TRAFFIC)
       database: $(SIMULATION)/vessel.s3db
"""

class CatalogueTestCase(unittest.TestCase):
	def setUp(self):
		self.root	= tempfile.mkdtemp()
		config		= os.path.join( self.root, 'config' )
		for d in [ 'simulation/aa/one', 'simulation/aa/two', 'simulation/bb/three', 'map/aa/one', 'map/bb/three',
				   'weather/aa/one/sunny', 'weather/aa/one/foggy', 'weather/aa/one/empty', 'weather/bb/three/sunny' ]:
			os.makedirs( os.path.join(config, d) )
		for w in [ 'aa/one/sunny', 'aa/one/foggy', 'bb/three/sunny' ]:
			open( os.path.join(config, 'weather', w, 'environment.s3db'), 'w' ).close()
		open( os.path.join(config, 'weather', 'aa', 'one', 'stray.txt'), 'w' ).close()

		self.ini	= os.path.join( config, 'cos.ini' )
		for path, text in [ (self.ini, INI.format(root=self.root)),
							(os.path.join(config, 'weather.yaml'), WEATHER),
							(os.path.join(config, 'vessel.yaml'), VESSELS) ]:
			with open( path, 'w' ) as f:
				f.write( text )

		self.vessels( 'aa/one', [
			('color=red scenario=low', 1),
			('scenario=low,high', 1),
			('scenario=high count=3', 1),
			('scenario=fleet', 1),
			('scenario=case1', 1),
			('scenario=case10', 1),
			('color=blue', 1),					# untagged: loads always
			('scenario=gone', 0),				# disabled
			(None, 1),							# no settings at all
		] )
		self.vessels( 'bb/three', [ ('scenario=low', 1) ] )
		return

	def tearDown(self):
		shutil.rmtree( self.root )
		return

	def vessels(self, site, rows):
		con	= sqlite3.connect( os.path.join(self.root, 'config', 'simulation', site, 'vessel.s3db') )
		con.execute( 'CREATE TABLE vessels (id INTEGER, settings TEXT, enabled INTEGER)' )
		con.executemany( 'INSERT INTO vessels VALUES (?,?,?)', [ (i, s, e) for i, (s, e) in enumerate(rows) ] )
		con.commit()
		con.close()
		return

	def test_site_and_settings(self):
		cat	= Catalogue( self.ini )
		self.assertEqual( cat.site, ('aa', 'one') )
		self.assertTrue( cat.settings['SIMULATION'].endswith(os.path.join('simulation', 'aa', 'one').replace(os.sep, '/')) )
		self.assertEqual( cat.settings['SCENARIO'], 'scenario-0:aa/one/sunny/low,fleet' )
		return

	def test_override_reaches_derived_variables(self):
		cat	= Catalogue( self.ini, {'country': 'bb', 'LOCATION': 'three', 'traffic': 'low'} )
		self.assertEqual( cat.site, ('bb', 'three') )
		self.assertTrue( cat.settings['SIMULATION'].endswith('simulation/bb/three') )
		self.assertEqual( cat.settings['SCENARIO'], 'scenario-0:bb/three/sunny/low' )
		return

	def test_sites(self):
		cat	= Catalogue( self.ini )
		self.assertEqual( cat.sites(), [('aa', 'one'), ('bb', 'three')] )
		self.assertEqual( cat.incomplete_sites(), [('aa', 'two', 'map')] )
		self.assertTrue( cat.has_site() )
		self.assertFalse( cat.has_site(('aa', 'two')) )
		return

	def test_weathers(self):
		cat	= Catalogue( self.ini )
		# 'empty' lacks its database, stray.txt is not a folder, the disabled module is ignored
		self.assertEqual( cat.weathers(), ['foggy', 'sunny'] )
		self.assertEqual( cat.weathers(('bb', 'three')), ['sunny'] )
		self.assertEqual( cat.weathers(('aa', 'two')), [] )
		return

	def test_traffic(self):
		t	= Catalogue( self.ini ).traffic()
		self.assertEqual( t.tags, {'case1': 1, 'case10': 1, 'fleet': 1, 'high': 4, 'low': 2} )
		self.assertEqual( t.untagged, 2 )
		self.assertEqual( t.disabled, 1 )
		self.assertEqual( t.overlaps(), [('case1', 'case10')] )
		return

	def test_loads_follows_engine(self):
		cat	= Catalogue( self.ini )
		self.assertEqual( cat.loads('low,fleet'), (3, 2) )
		self.assertEqual( cat.loads('high'), (4, 2) )
		self.assertEqual( cat.loads('case10'), (2, 2) )		# substring: case1 loads too
		self.assertEqual( cat.loads('case1'), (1, 2) )
		self.assertEqual( cat.loads('nosuch'), (0, 2) )
		# Same answer as the engine, record by record
		for settings, enabled in cat.records():
			if enabled and settings and 'scenario=' in settings:
				expected	= Actor.match_scanario( ArgList(settings), {'scenario': 'low,fleet'} )
				self.assertEqual( Actor.match_scanario(Catalogue.args(settings), {'scenario': 'low,fleet'}), expected )
		return

	def test_check(self):
		self.assertEqual( Catalogue(self.ini).check(), [] )
		problems	= Catalogue( self.ini, {'WEATHER': 'empty', 'TRAFFIC': 'low,gone'} ).check()
		self.assertEqual( len(problems), 2 )
		self.assertIn( 'WEATHER=empty', problems[0] )
		self.assertIn( 'gone', problems[1] )
		self.assertIn( 'no simulation or map folder', Catalogue(self.ini, {'LOCATION': 'two'}).check()[0] )
		return

	def test_report(self):
		text	= Catalogue( self.ini ).report()
		self.assertIn( 'site      aa/one', text )
		self.assertIn( 'WEATHER   foggy sunny*', text )
		self.assertIn( 'fleet*(1)', text )
		self.assertIn( 'low*(2)', text )
		self.assertIn( 'aa/two', text )
		self.assertIn( 'TRAFFIC=case10 also loads the vessels tagged case1', text )
		self.assertIn( 'loads 5 vessels (3 tagged, 2 untagged)', text )
		self.assertNotIn( 'problem', text )
		self.assertNotIn( 'SITES', Catalogue(self.ini).report(['weather']) )
		with self.assertRaises( ValueError ):
			Catalogue( self.ini ).report( ['bogus'] )
		return

	def test_generator_catalogue(self):
		scenarios	= ScenarioGenerator.catalogue( self.ini )
		combos		= scenarios[ScenarioGenerator.SITE_SCENARIO]
		self.assertEqual( len(combos), 2*5 + 1*1 )
		self.assertIn( ('bb', 'three', 'sunny', 'low'), combos )
		self.assertNotIn( ('bb', 'three', 'sunny', 'high'), combos )
		self.assertFalse( [ c for c in combos if c[1] == 'two' or c[2] == 'empty' or c[3] == 'gone' ] )
		return

	def test_generator_catalogue_restricted(self):
		combos	= ScenarioGenerator.catalogue( self.ini, weathers=['sunny'], traffic=['low'] )[ScenarioGenerator.SITE_SCENARIO]
		self.assertEqual( combos, [('aa', 'one', 'sunny', 'low'), ('bb', 'three', 'sunny', 'low')] )
		combos	= ScenarioGenerator.catalogue( self.ini, country='bb' )[ScenarioGenerator.SITE_SCENARIO]
		self.assertEqual( combos, [('bb', 'three', 'sunny', 'low')] )
		with self.assertRaises( ValueError ):
			ScenarioGenerator.catalogue( self.ini, traffic=['gone'] )
		with self.assertRaises( ValueError ):
			ScenarioGenerator.catalogue( self.ini, weathers=['foggy'], country='bb' )
		return

	def test_generator_declarations(self):
		scenarios	= ScenarioGenerator.catalogue( self.ini )
		gen			= ScenarioGenerator( os.path.dirname(self.ini), 'run $$COS_CONFIG$$', scenarios )
		gen.maxcount	= -1
		cases		= gen.permutation( [], list(scenarios.keys()), [] )
		self.assertEqual( len(cases), 11 )
		text		= gen.declarations( cases[0] ).replace_text( '$$COUNTRY$$/$$LOCATION$$/$$WEATHER$$/$$TRAFFIC$$' )
		self.assertEqual( text, '/'.join(cases[0][1][0][1]) )
		self.assertEqual( len(gen.select(cases, 'bb')), 1 )
		return


if __name__ == '__main__':
	unittest.main()
