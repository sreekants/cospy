#!/usr/bin/python
# Filename: BayesianNetwork.py
# Description: Discrete Bayesian network with GeNIe XDSL input and output

import xml.etree.ElementTree as ET

import numpy as np

TOLERANCE		= 1e-6		# Allowed error in a row sum
FILE_TOLERANCE	= 1e-5		# Files written with 6 significant digits, e.g. 0.333333 x 3


class BayesianNetwork:
	""" A DAG of discrete nodes, each with one conditional probability table.

	Tables are held in the COS orientation: rows are parent configurations in
	parent order (first parent slowest), columns are the node's states.
	"""

	def __init__(self, name=''):
		""" Constructor
		Arguments
			name -- Name of the network
		"""
		self.name		= name
		self.order		= []		# Node names, in insertion order
		self.labels		= {}		# Node -> state labels
		self.captions	= {}		# Node -> caption
		self.arcs		= {}		# Node -> parents, in arc insertion order
		self.tables		= {}		# Node -> array (*parent cardinalities, cardinality)
		self.version	= 0			# Bumped on every change, so engines drop stale caches
		return

	def add(self, node, states, caption=None):
		""" Adds a node
		Arguments
			node -- Node name
			states -- State labels, in order
			caption -- Human-readable caption; defaults to the name
		"""
		states	= [ str(s) for s in states ]
		if node in self.labels:
			raise ValueError( f'{node}: already a node in the network' )
		if len( states ) < 1 or len( set(states) ) != len( states ):
			raise ValueError( f'{node}: states must be non-empty and unique, got {states}' )

		self.order.append( node )
		self.labels[node]	= states
		self.captions[node]	= caption if caption is not None else node
		self.arcs[node]		= []
		self.tables[node]	= None
		self.version		+= 1
		return

	def add_arc(self, parent, child):
		""" Adds an arc. The child's table is cleared, since its shape changes.
		Arguments
			parent -- Parent node name
			child -- Child node name
		"""
		for node in (parent, child):
			self.check( node )
		if parent in self.arcs[child]:
			raise ValueError( f'{parent} -> {child}: arc already present' )
		if parent == child or child in self.ancestors( [parent] ):
			raise ValueError( f'{parent} -> {child}: arc would create a cycle' )

		self.arcs[child].append( parent )
		self.tables[child]	= None
		self.version		+= 1
		return

	def check(self, node):
		""" Raises when a node is not in the network
		Arguments
			node -- Node name
		"""
		if node not in self.labels:
			raise KeyError( f'{node}: not a node in the network' )
		return

	# --- structure -----------------------------------------------------------

	def names(self):
		""" Node names, in insertion order
		"""
		return list( self.order )

	def states(self, node):
		""" State labels of a node
		Arguments
			node -- Node name
		"""
		self.check( node )
		return list( self.labels[node] )

	def cardinality(self, node):
		""" Number of states of a node
		Arguments
			node -- Node name
		"""
		self.check( node )
		return len( self.labels[node] )

	def caption(self, node):
		""" Caption of a node
		Arguments
			node -- Node name
		"""
		self.check( node )
		return self.captions[node]

	def parents(self, node):
		""" Parents of a node, in the order the stored table is indexed by
		Arguments
			node -- Node name
		"""
		self.check( node )
		return list( self.arcs[node] )

	def children(self, node):
		""" Children of a node, in insertion order
		Arguments
			node -- Node name
		"""
		self.check( node )
		return [ n for n in self.order if node in self.arcs[n] ]

	def ancestors(self, nodes):
		""" The given nodes and every ancestor of them
		Arguments
			nodes -- Iterable of node names
		"""
		found	= set()
		pending	= list( nodes )
		while pending:
			node	= pending.pop()
			if node in found:
				continue
			self.check( node )
			found.add( node )
			pending.extend( self.arcs[node] )

		return found

	def topological(self):
		""" Node names with every parent before its children, otherwise in insertion order
		"""
		result	= []
		placed	= set()
		while len( result ) < len( self.order ):
			for node in self.order:
				if node not in placed and all( p in placed for p in self.arcs[node] ):
					result.append( node )
					placed.add( node )
					break

		return result

	def size(self):
		""" Number of nodes
		"""
		return len( self.order )

	def size_arcs(self):
		""" Number of arcs
		"""
		return sum( len(p) for p in self.arcs.values() )

	def dim(self):
		""" Number of free parameters: per node, (states - 1) for each parent configuration
		"""
		return sum( (self.cardinality(n) - 1) * self.configurations(n) for n in self.order )

	def configurations(self, node):
		""" Number of parent configurations of a node, the row count of its table
		Arguments
			node -- Node name
		"""
		return int( np.prod([ self.cardinality(p) for p in self.parents(node) ]) )

	# --- tables --------------------------------------------------------------

	def set_table(self, node, table, parents=None, tolerance=TOLERANCE):
		""" Sets a node's table
		Arguments
			node -- Node name
			table -- (parent configurations x states) array, or a 1-D vector for a root node
			parents -- Parent order the rows are indexed by; defaults to parents(node)
			tolerance -- Allowed error in a row sum
		"""
		actual		= self.parents( node )
		parents		= list( parents ) if parents is not None else actual
		if sorted( parents ) != sorted( actual ) or len( set(parents) ) != len( parents ):
			raise ValueError( f'{node}: declared parents {sorted(parents)} != network parents {sorted(actual)}' )

		cols		= self.cardinality( node )
		rows		= self.configurations( node )
		table		= np.asarray( table, dtype=float )
		table		= table.reshape( 1, -1 ) if table.ndim == 1 else table

		if table.shape != (rows, cols):
			raise ValueError( f'{node}: table is {table.shape}, expected {(rows, cols)}' )
		if (table < 0).any():
			raise ValueError( f'{node}: negative probabilities' )
		sums		= table.sum( axis=1 )
		bad			= np.flatnonzero( np.abs(sums - 1.0) > tolerance )
		if bad.size:
			raise ValueError( f'{node}: {bad.size} row(s) do not sum to 1, '
							  f'first is row {int(bad[0])} summing to {sums[bad[0]]:.6f}' )

		array		= table.reshape( *[ self.cardinality(p) for p in parents ], cols )
		array		= np.transpose( array, [ parents.index(p) for p in actual ] + [len(actual)] )

		self.tables[node]	= np.ascontiguousarray( array )
		self.version		+= 1
		return

	def table(self, node, parents=None):
		""" A node's table in the COS orientation
		Arguments
			node -- Node name
			parents -- Parent order for the rows; defaults to parents(node)
		Returns
			(parent configurations x states) array, or None when no table is set
		"""
		actual		= self.parents( node )
		parents		= list( parents ) if parents is not None else actual
		if sorted( parents ) != sorted( actual ):
			raise ValueError( f'{node}: requested parents {sorted(parents)} != network parents {sorted(actual)}' )

		array		= self.tables[node]
		if array is None:
			return None

		array		= np.transpose( array, [ actual.index(p) for p in parents ] + [len(actual)] )
		return array.reshape( -1, self.cardinality(node) ).copy()

	def factor(self, node):
		""" A node's table as an array over (*parents(node), node)
		Arguments
			node -- Node name
		"""
		self.check( node )
		return self.tables[node]

	def errors(self):
		""" Problems that keep the network from being used for inference
		"""
		missing	= [ n for n in self.order if self.tables[n] is None ]
		return [ f'no table supplied for {missing}' ] if missing else []

	# --- files ---------------------------------------------------------------

	@staticmethod
	def load(path):
		""" Reads the XDSL subset COS writes: <cpt> nodes with states, parents and probabilities
		Arguments
			path -- Path to an .xdsl file
		"""
		root	= ET.parse( path ).getroot()
		if root.tag != 'smile':
			raise ValueError( f'{path}: root element is <{root.tag}>, expected <smile>' )

		genie	= root.find( 'extensions/genie' )
		app		= genie.get( 'app', '' ) if genie is not None else ''
		if app.startswith( 'aGrUM' ):			# aGrUM writes parents in reverse of GeNIe's order
			raise ValueError( f'{path}: written by {app}, whose probability order GeNIe misreads; regenerate it' )

		nodes	= root.find( 'nodes' )
		if nodes is None:
			raise ValueError( f'{path}: no <nodes> element' )

		bn		= BayesianNetwork( root.get('id', '') )
		pending	= []
		for element in nodes:
			node	= element.get( 'id' )
			if element.tag != 'cpt':
				raise ValueError( f'{path}: node {node} is <{element.tag}>; only <cpt> is supported' )

			unknown	= { c.tag for c in element } - { 'state', 'parents', 'probabilities' }
			if unknown:
				raise ValueError( f'{path}: node {node} has unsupported elements {sorted(unknown)}' )

			bn.add( node, [ s.get('id') for s in element.findall('state') ] )
			for parent in (element.findtext('parents') or '').split():
				bn.add_arc( parent, node )

			text	= element.findtext( 'probabilities' )
			if text is None:
				raise ValueError( f'{path}: node {node} has no <probabilities>' )
			values	= np.array( [ float(v) for v in text.split() ] )
			rows	= bn.configurations( node )
			if values.size != rows * bn.cardinality( node ):
				raise ValueError( f'{path}: node {node} has {values.size} probabilities, '
								  f'expected {rows * bn.cardinality(node)}' )
			pending.append( (node, values.reshape(rows, -1)) )

		for node, table in pending:
			bn.set_table( node, table, tolerance=FILE_TOLERANCE )

		return bn

	def save(self, path, colours=None):
		""" Writes the network as XDSL that GeNIe opens
		Arguments
			path -- Output path
			colours -- Node -> GeNIe interior colour (hex, no '#'); optional
		"""
		problems	= self.errors()
		if problems:
			raise ValueError( '; '.join(problems) )

		colours		= colours or {}
		root		= ET.Element( 'smile', version='1.0', id=self.name )
		nodes		= ET.SubElement( root, 'nodes' )

		for node in self.topological():
			element	= ET.SubElement( nodes, 'cpt', id=node )
			for state in self.labels[node]:
				ET.SubElement( element, 'state', id=state )
			if self.arcs[node]:
				ET.SubElement( element, 'parents' ).text	= ' '.join( self.arcs[node] )
			ET.SubElement( element, 'probabilities' ).text	= ' '.join( repr(float(v)) for v in self.tables[node].ravel() )

		genie		= ET.SubElement( ET.SubElement(root, 'extensions'), 'genie', version='1.0', app='COS', name=self.name )
		for node in self.topological():
			element	= ET.SubElement( genie, 'node', id=node )
			ET.SubElement( element, 'name' ).text	= node		# GeNIe reads <name> as the caption; keep the id
			if node in colours:
				ET.SubElement( element, 'interior', color=colours[node] )

		tree		= ET.ElementTree( root )
		ET.indent( tree, space='  ' )
		tree.write( path, encoding='utf-8', xml_declaration=True )
		return path

	def __repr__(self):
		return f'BayesianNetwork({self.name!r}) {self.size()} nodes, {self.size_arcs()} arcs'
