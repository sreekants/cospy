#!/usr/bin/python
# Filename: Hull.py
# Description: A vessel's hull footprint, a length x beam rectangle on its heading, and the scale at
#	which two footprints touch

import math
import numpy as np
from shapely.geometry import Polygon

DEFAULT_LENGTH	= 10.0		# Metres, for a vessel with neither a ship model nor a dimension
DEFAULT_BEAM	= 3.0

class Hull:
	""" A hull footprint: a rectangle of the vessel's length and beam, centred on its position and
	turned to its heading. Lengths are in metres, as the simulation runs.
	"""
	def __init__(self, centre, axis, length, beam):
		""" Constructor
		Arguments
			centre -- (x, y) of the footprint's centre, in metres
			axis -- Unit vector (x, y) of the heading, bow-wards
			length -- Length overall, in metres
			beam -- Greatest breadth, in metres
		"""
		self.centre	= np.array( centre[:2], dtype=float )
		self.axis	= np.array( axis[:2], dtype=float )
		self.normal	= np.array( (-self.axis[1], self.axis[0]) )
		self.length	= float( length )
		self.beam	= float( beam )
		return

	@property
	def empty(self)->bool:
		""" True when the footprint has no area, e.g. a fleet controller
		"""
		return (self.length <= 0.0) or (self.beam <= 0.0)

	def half_width(self, n)->float:
		""" Half the footprint's extent along a unit direction
		Arguments
			n -- Unit vector
		"""
		return 0.5*self.length*abs( float(np.dot(self.axis, n)) ) + 0.5*self.beam*abs( float(np.dot(self.normal, n)) )

	def corners(self, scale=1.0):
		""" Corners of the footprint, scaled about its centre
		Arguments
			scale -- Multiplier of the length and beam
		"""
		a	= 0.5*scale*self.length*self.axis
		b	= 0.5*scale*self.beam*self.normal
		c	= self.centre
		return [ tuple(c+a+b), tuple(c+a-b), tuple(c-a-b), tuple(c-a+b) ]

	def touch_scale(self, other:'Hull')->float:
		""" Smallest k at which this footprint and the other, each scaled by k about its own centre, touch:
		they overlap at any scale at or above it. 1 means the hulls just touch; below 1 they overlap.
		Exact for two rectangles by the separating axis theorem: at scale k the footprints are apart
		along an edge normal n when |d.n| > k (h1(n) + h2(n)), so the touching scale is the largest
		|d.n| / (h1(n) + h2(n)) over the four edge normals.
		Arguments
			other -- The other footprint
		Returns
			The scale, or math.inf when either footprint is empty
		"""
		if self.empty or other.empty:
			return math.inf

		d		= other.centre - self.centre
		scale	= 0.0
		for n in ( self.axis, self.normal, other.axis, other.normal ):
			reach	= self.half_width(n) + other.half_width(n)
			scale	= max( scale, abs(float(np.dot(d, n))) / reach )
		return scale

	def clearance(self, other:'Hull')->float:
		""" Open water between the two hulls at their true size, in metres; 0 when they touch or overlap
		Arguments
			other -- The other footprint
		"""
		if self.empty or other.empty:
			return float( np.linalg.norm(other.centre - self.centre) )
		return float( Polygon(self.corners()).distance(Polygon(other.corners())) )

	@property
	def reach(self)->float:
		""" Half the diagonal: the farthest any point of the footprint lies from its centre
		"""
		return 0.5*math.hypot( self.length, self.beam )

	@staticmethod
	def size_of(vessel):
		""" Length and beam of a vessel: its ship model's, else its record's dimension, else the default
		Arguments
			vessel -- Vessel, with an optional model and config
		Returns
			(length, beam) in metres
		"""
		model	= getattr( vessel, 'model', None )
		ship	= getattr( model, 'ship', None ) if model is not None else None
		if ship is not None:
			return float( ship.length ), float( ship.width )

		# A vessel without a ship model: its record's dimension, as length and beam
		config	= getattr( vessel, 'config', None ) or {}
		dims	= config.get( 'length' ) if hasattr( config, 'get' ) else None
		if dims and len(dims) >= 2:
			return float( dims[0] ), float( dims[1] )
		return DEFAULT_LENGTH, DEFAULT_BEAM

	@staticmethod
	def of(vessel)->'Hull':
		""" The footprint of a vessel where it is now. A vessel at rest keeps the heading it last had
		under way (none at all: east), so a stopped hull does not swing to a default.
		Arguments
			vessel -- Vessel, with location, velocity and optionally model and config
		"""
		if getattr( vessel, 'meta', False ):			# A fleet controller is not at sea
			return Hull( vessel.location, (1.0, 0.0), 0.0, 0.0 )

		axis	= getattr( vessel, '_hull_axis', None )
		v		= np.array( vessel.velocity[:2], dtype=float )
		speed	= float( np.linalg.norm(v) )
		if speed > 1e-9:
			axis	= v / speed
			vessel._hull_axis	= axis
		if axis is None:
			axis	= np.array( (1.0, 0.0) )

		length, beam	= Hull.size_of( vessel )
		return Hull( vessel.location, axis, length, beam )


if __name__ == "__main__":
	a	= Hull( (0, 0), (1, 0), 294, 32.3 )
	b	= Hull( (0, 300), (0, 1), 294, 32.3 )
	print( a.touch_scale(b), a.clearance(b) )
