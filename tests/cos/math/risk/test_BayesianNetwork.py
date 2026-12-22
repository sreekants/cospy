#!/usr/bin/python
# Filename: test_BayesianNetwork.py
# Description: Test cases for reading XDSL files written by COS and by aGrUM

from cos.math.risk.BayesianNetwork import BayesianNetwork

import numpy as np
import os, tempfile, unittest

# A node C with parents A (2 states) and B (3 states). Row r of P(C | A, B) is [p, 1-p].
P		= { (a, b): 0.1 * (1 + a * 3 + b) for a in range(2) for b in range(3) }

def xdsl(app, rows):
	cells	= ' '.join( f'{p:g} {1-p:g}' for p in rows )
	return f'''<?xml version="1.0" ?>
<smile version="1.0" id="toy">
  <nodes>
    <cpt id="A"><state id="a0" /><state id="a1" /><probabilities>0.5 0.5</probabilities></cpt>
    <cpt id="B"><state id="b0" /><state id="b1" /><state id="b2" /><probabilities>0.2 0.3 0.5</probabilities></cpt>
    <cpt id="C"><state id="yes" /><state id="no" /><parents>A B</parents><probabilities>{cells}</probabilities></cpt>
  </nodes>
  <extensions><genie version="1.0" app="{app}" name="toy" /></extensions>
</smile>
'''

class BayesianNetworkTestCase(unittest.TestCase):
	def load(self, text):
		with tempfile.NamedTemporaryFile( 'w', suffix='.xdsl', delete=False ) as f:
			f.write( text )
		try:
			return BayesianNetwork.load( f.name )
		finally:
			os.unlink( f.name )

	def check(self, bn):
		table	= bn.tables['C']
		for (a, b), p in P.items():
			self.assertAlmostEqual( table[a, b, 0], p )

	def test_genie_order(self):
		""" COS and GeNIe vary the last parent fastest """
		self.check( self.load(xdsl('COS', [ P[a, b] for a in range(2) for b in range(3) ])) )

	def test_agrum_order(self):
		""" aGrUM varies the first parent fastest; the loader converts it """
		self.check( self.load(xdsl('aGrUM 3.1.1', [ P[a, b] for b in range(3) for a in range(2) ])) )

	def test_saved_agrum_file_reloads_unchanged(self):
		""" A converted aGrUM file saves in GeNIe order and reads back the same """
		bn		= self.load( xdsl('aGrUM 3.1.1', [ P[a, b] for b in range(3) for a in range(2) ]) )
		with tempfile.TemporaryDirectory() as d:
			path	= bn.save( os.path.join(d, 'toy.xdsl') )
			self.check( BayesianNetwork.load(path) )

	def test_config_models_load(self):
		""" Every risk network under COS_CONFIG loads """
		folder	= os.path.join( os.environ.get('COS_CONFIG', os.path.join(os.path.dirname(__file__), *[os.pardir]*4, 'config')), 'risk' )
		files	= [ f for f in os.listdir(folder) if f.endswith('.xdsl') ] if os.path.isdir(folder) else []
		if not files:
			self.skipTest( f'no .xdsl files in {folder}' )
		for name in files:
			with self.subTest( name=name ):
				self.assertEqual( BayesianNetwork.load(os.path.join(folder, name)).errors(), [] )

if __name__ == '__main__':
	unittest.main()
