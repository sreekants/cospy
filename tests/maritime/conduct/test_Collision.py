#!/usr/bin/python
# Filename: test_Collision.py
# Description: Test cases for hull footprints and the Collision conduct monitor

import math
import unittest
from types import SimpleNamespace as NS

import numpy as np

from cos.math.geometry.Hull import Hull, DEFAULT_LENGTH, DEFAULT_BEAM
from maritime.conduct.collision.Collision import Collision

CONTAINER	= (294.0, 32.3)		# container.yaml: length, width


def vessel(vid, x, y, vx, vy, size=CONTAINER, dims=None, meta=False):
	""" A vessel as the monitor sees it: location, velocity, ship model, record config """
	model	= NS( ship=NS(length=size[0], width=size[1]) ) if size is not None else None
	config	= { 'length': list(dims) } if dims is not None else {}
	return NS( vid=vid, recid=vid, location=np.array((x, y, 0.0)), velocity=np.array((vx, vy, 0.0)),
			   model=model, config=config, meta=meta )


class HullTestCase(unittest.TestCase):
	def test_head_on_bows_touching_is_scale_one(self):
		a	= Hull.of( vessel(1, 0, 0, 5, 0) )
		b	= Hull.of( vessel(2, 294, 0, -5, 0) )		# Centres one length apart: bow to bow
		self.assertAlmostEqual( a.touch_scale(b), 1.0 )
		self.assertAlmostEqual( a.clearance(b), 0.0 )

	def test_centres_metres_apart_overlap_although_far_over_one_metre(self):
		# Case 12 of the Imazu runs: centres 3.6 m apart, recorded as no collision under the old rule
		a	= Hull.of( vessel(1, 0, 0, 0, -5) )
		b	= Hull.of( vessel(2, 3.6, 0, 0, 5) )
		self.assertLess( a.touch_scale(b), 1.0 )

	def test_bow_into_mid_ship_is_a_collision(self):
		a	= Hull.of( vessel(1, 0, 0, 5, 0) )				# Heading east
		b	= Hull.of( vessel(2, 0, 160, 0, -5) )			# Heading north (y south), bow 13 m into a's side
		self.assertLess( a.touch_scale(b), 1.0 )

	def test_near_miss_has_its_clearance_in_metres(self):
		a	= Hull.of( vessel(1, 0, 0, 5, 0) )
		b	= Hull.of( vessel(2, 0, 32.3 + 5.0, 5, 0) )		# Parallel, side by side, 5 m of water between
		self.assertGreater( a.touch_scale(b), 1.0 )
		self.assertAlmostEqual( a.clearance(b), 5.0, places=6 )

	def test_touching_scale_grows_with_distance(self):
		a	= Hull.of( vessel(1, 0, 0, 5, 0) )
		near, far	= Hull.of( vessel(2, 0, 100, 5, 0) ), Hull.of( vessel(3, 0, 1000, 5, 0) )
		self.assertAlmostEqual( a.touch_scale(near), 100/32.3 )
		self.assertAlmostEqual( a.touch_scale(far), 1000/32.3 )

	def test_beam_counts_not_only_length(self):
		# Abeam at 20 m: a centre-distance test with the length would call it a collision of 294 m hulls,
		# but they are side by side with water between only when the beam is under 20 m
		a	= Hull.of( vessel(1, 0, 0, 5, 0, size=(100, 10)) )
		b	= Hull.of( vessel(2, 0, 20, 5, 0, size=(100, 10)) )
		self.assertAlmostEqual( a.touch_scale(b), 2.0 )
		self.assertAlmostEqual( a.clearance(b), 10.0, places=6 )

	def test_a_stopped_vessel_keeps_its_last_heading(self):
		v	= vessel(1, 0, 0, 0, 5)						# Under way, heading y
		Hull.of( v )
		v.velocity	= np.zeros(3)
		h	= Hull.of( v )
		np.testing.assert_allclose( h.axis, (0.0, 1.0) )

	def test_a_vessel_never_under_way_lies_east(self):
		h	= Hull.of( vessel(1, 0, 0, 0, 0) )
		np.testing.assert_allclose( h.axis, (1.0, 0.0) )

	def test_size_falls_back_to_the_record_dimension_then_the_default(self):
		self.assertEqual( Hull.size_of(vessel(1, 0, 0, 1, 0, size=None, dims=(10, 3, -1))), (10.0, 3.0) )
		self.assertEqual( Hull.size_of(vessel(1, 0, 0, 1, 0, size=None)), (DEFAULT_LENGTH, DEFAULT_BEAM) )

	def test_touching_scale_agrees_with_polygon_intersection(self):
		# Just under the scale the scaled footprints are apart; just over it they overlap
		from shapely.geometry import Polygon
		rng	= np.random.default_rng( 1987 )
		for _ in range( 2000 ):
			hulls	= []
			for _ in range( 2 ):
				t	= rng.uniform( 0, 2*math.pi )
				hulls.append( Hull( rng.uniform(-500, 500, 2), (math.cos(t), math.sin(t)),
									rng.uniform(5, 300), rng.uniform(2, 50) ) )
			k	= hulls[0].touch_scale( hulls[1] )
			lo	= [ Polygon(h.corners(k*(1-1e-6))) for h in hulls ]
			hi	= [ Polygon(h.corners(k*(1+1e-6))) for h in hulls ]
			self.assertFalse( lo[0].intersects(lo[1]) )
			self.assertTrue( hi[0].intersects(hi[1]) )

	def test_a_fleet_controller_never_touches(self):
		a	= Hull.of( vessel(1, 0, 0, 5, 0) )
		c	= Hull.of( vessel(2, 0, 0, 0, 0, size=None, dims=(0, 0, 0), meta=True) )
		self.assertEqual( a.touch_scale(c), math.inf )


class Data:
	def __init__(self):
		self.rows	= []
	def push(self, table, row):
		self.rows.append( (table, row) )


class Sim:
	def __init__(self):
		self.data, self.tick	= Data(), 0
		self.clock	= NS( step=1.0 )
	def seconds(self):
		return float( self.tick )
	def tickcount(self):
		return self.tick


class CollisionMonitorTestCase(unittest.TestCase):
	def setUp(self):
		self.ctxt	= NS( sim=Sim() )
		self.mon	= Collision()
		self.mon.setup( self.ctxt, {'arg': 'scale=1:1 interest=100 track=50 collision=1 epoch=10'} )
		self.posts	= []
		self.mon.regulate	= lambda ctxt, v, msg, arg: self.posts.append( (msg, arg) )

	def tick(self, a, b):
		""" One pass over the pair, as evaluate() makes it """
		self.mon.hulls	= {}
		d	= float( np.linalg.norm(a.location - b.location) )
		self.mon.on_monitor_vessel( self.ctxt, None, (a, b, d), None )
		self.ctxt.sim.tick	+= 1

	def rows(self, table):
		return [ r for t, r in self.ctxt.sim.data.rows if t == table ]

	def test_a_contact_lasting_many_ticks_is_one_collision(self):
		a, b	= vessel(1, 0, 0, 5, 0), vessel(2, 0, 0, -5, 0)
		for x in (200, 100, 50, 0, -50, -100):			# b sails through a, in contact for several ticks
			b.location	= np.array((x, 0.0, 0.0))
			self.tick( a, b )
		self.assertEqual( len(self.rows('fact_collision')), 1 )
		self.assertEqual( self.rows('fact_collision')[0][:2], (1, 2) )

	def test_parting_and_meeting_again_is_a_second_collision(self):
		a, b	= vessel(1, 0, 0, 5, 0), vessel(2, 0, 0, -5, 0)
		for x in (0, 2000, 0):
			b.location	= np.array((x, 0.0, 0.0))
			self.tick( a, b )
		self.assertEqual( len(self.rows('fact_collision')), 2 )

	def test_a_near_miss_records_no_collision_and_its_clearance_as_the_approach(self):
		a, b	= vessel(1, 0, 0, 5, 0), vessel(2, 0, 0, 5, 0)
		for y in (300, 100, 37.3, 100, 300):				# Closest: 5 m of water between parallel hulls
			b.location	= np.array((0.0, y, 0.0))
			self.tick( a, b )
		self.mon.context	= self.ctxt
		self.mon.watcher.flush( self.ctxt.sim.tick )
		self.assertEqual( self.rows('fact_collision'), [] )
		approach	= self.rows('fact_approach')
		self.assertEqual( len(approach), 1 )
		self.assertAlmostEqual( approach[0][3], 5.0, places=3 )
		self.assertAlmostEqual( self.posts[0][1][3], 5.0, places=3 )

	def test_a_pair_beyond_the_interest_scale_is_ignored(self):
		a, b	= vessel(1, 0, 0, 5, 0, size=(10, 3)), vessel(2, 0, 400, 5, 0, size=(10, 3))	# 400 m > 100 x 3 m beams
		self.tick( a, b )
		self.mon.context	= self.ctxt
		self.mon.watcher.flush( self.ctxt.sim.tick )
		self.assertEqual( self.ctxt.sim.data.rows, [] )


if __name__ == "__main__":
	unittest.main()
