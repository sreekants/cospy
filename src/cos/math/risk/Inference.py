#!/usr/bin/python
# Filename: Inference.py
# Description: Exact inference on a discrete Bayesian network with hard evidence

import numpy as np


class Joint:
	""" A joint posterior over a few nodes, indexed by {node: state label}
	"""

	def __init__(self, bn, nodes, table):
		""" Constructor
		Arguments
			bn -- Bayesian network
			nodes -- Node names, in the order of the table's axes
			table -- Normalised probability array
		"""
		self.bn		= bn
		self.nodes	= list( nodes )
		self.table	= table
		return

	def __getitem__(self, assignment):
		""" Probability of one assignment
		Arguments
			assignment -- {node: state label} naming every node of the joint
		"""
		if set( assignment ) != set( self.nodes ):
			raise KeyError( f'assignment {sorted(assignment)} must name exactly {sorted(self.nodes)}' )

		index	= tuple( self.bn.states(n).index(assignment[n]) for n in self.nodes )
		return float( self.table[index] )


class Inference:
	""" Junction-tree inference (Shafer-Shenoy), compiled once per network structure.

	infer() sets the evidence; posterior() and joint() then answer from it.
	Messages are computed on demand and shared by every query until the next
	infer(). A joint over nodes that share no clique falls back to variable
	elimination; name such sets in joints to keep them in one clique.
	"""

	def __init__(self, bn, joints=()):
		""" Constructor
		Arguments
			bn -- Bayesian network with every table set
			joints -- Node sets whose joint posterior will be asked for
		"""
		problems	= bn.errors()
		if problems:
			raise ValueError( '; '.join(problems) )
		if bn.size() > 52:
			raise ValueError( f'{bn.size()} nodes; at most 52 are supported' )

		self.bn			= bn
		self.joints		= [ list(j) for j in joints ]
		for nodes in self.joints:
			for node in nodes:
				bn.check( node )

		self.evidence	= {}		# Node -> state index
		self.compile()
		return

	# --- compilation ---------------------------------------------------------

	def compile(self):
		""" Builds the junction tree and the clique potentials for the network as it is now
		"""
		bn				= self.bn
		names			= bn.names()
		self.axis		= { n: i for i, n in enumerate(names) }		# Node -> einsum axis
		self.version	= bn.version

		cliques			= self.triangulate( names )
		self.cliques	= [ sorted(c, key=self.axis.get) for c in cliques ]
		self.tree		= self.span( cliques )

		# Each table, and each node's evidence, goes to the smallest clique that holds it
		def home(members):
			return min( (i for i, c in enumerate(cliques) if members <= c), key=lambda i: len(cliques[i]) )

		self.home		= { n: home({n}) for n in names }
		tables			= { i: [] for i in range(len(cliques)) }
		for n in names:
			tables[ home(set(bn.parents(n)) | {n}) ].append( n )

		self.base		= []
		for i, clique in enumerate( self.cliques ):
			operands	= []
			for n in tables[i]:
				operands	+= [ bn.factor(n), [ self.axis[p] for p in bn.parents(n) ] + [ self.axis[n] ] ]
			shape		= [ bn.cardinality(n) for n in clique ]
			operands	+= [ np.ones(shape), [ self.axis[n] for n in clique ] ]
			self.base.append( np.einsum( *operands, [ self.axis[n] for n in clique ] ) )

		self.plans		= {}		# (query, evidence nodes) -> variable-elimination fallback
		self.reset()
		return

	def triangulate(self, names):
		""" Cliques of a triangulation of the moral graph, by greedy min-fill elimination
		Arguments
			names -- Node names
		Returns
			List of maximal cliques, as sets
		"""
		bn		= self.bn
		edges	= { n: set() for n in names }
		def link(group):
			for a in group:
				edges[a].update( m for m in group if m != a )

		for n in names:
			link( bn.parents(n) + [n] )
		for nodes in self.joints:
			link( nodes )

		cliques	= []
		left	= set( names )
		while left:
			def cost(n):
				near	= edges[n] & left
				fill	= sum( 1 for a in near for b in near if a < b and b not in edges[a] )
				return ( fill, int(np.prod([ bn.cardinality(m) for m in near | {n} ])), self.axis[n] )

			node	= min( left, key=cost )
			clique	= (edges[node] & left) | {node}
			link( clique )
			left.discard( node )
			if not any( clique <= c for c in cliques ):
				cliques	= [ c for c in cliques if not c <= clique ] + [ clique ]

		return cliques

	def span(self, cliques):
		""" Maximum spanning tree over separator size (Prim), as clique -> neighbours
		Arguments
			cliques -- List of sets
		"""
		tree	= { i: [] for i in range(len(cliques)) }
		inside	= {0}
		while len( inside ) < len( cliques ):
			_, a, b	= max( (len(cliques[a] & cliques[b]), a, b)
						   for a in inside for b in range(len(cliques)) if b not in inside )
			tree[a].append( b )
			tree[b].append( a )
			inside.add( b )

		return tree

	# --- queries -------------------------------------------------------------

	def reset(self):
		""" Drops every result computed for the previous evidence
		"""
		self.potentials	= {}		# Clique -> potential with evidence applied
		self.messages	= {}		# (from, to) -> message
		self.beliefs	= {}		# Clique -> unnormalised belief
		self.results	= {}		# Query tuple -> normalised array
		return

	def infer(self, evidence=None):
		""" Sets the evidence for the following queries
		Arguments
			evidence -- {node: state label}; hard evidence only
		Returns
			self
		"""
		indices		= {}
		for node, state in (evidence or {}).items():
			states	= self.bn.states( node )
			if state not in states:
				raise ValueError( f'{node}: unknown state {state!r}, expected one of {states}' )
			indices[node]	= states.index( state )

		if self.version != self.bn.version:
			self.compile()

		self.evidence	= indices
		self.reset()
		return self

	def posterior(self, node):
		""" Posterior of one node given the evidence
		Arguments
			node -- Node name
		Returns
			{state label: probability}
		"""
		self.bn.check( node )
		table	= self.compute( (node,) )
		return dict( zip(self.bn.states(node), (float(p) for p in table)) )

	def joint(self, nodes):
		""" Joint posterior of several nodes given the evidence
		Arguments
			nodes -- Iterable of node names
		"""
		nodes	= tuple( sorted(set(nodes), key=self.axis.get) )
		for node in nodes:
			self.bn.check( node )
		return Joint( self.bn, nodes, self.compute(nodes) )

	def compute(self, query):
		""" Normalised posterior array over the query nodes, in query order
		Arguments
			query -- Tuple of node names
		"""
		if query in self.results:
			return self.results[query]

		if self.version != self.bn.version:
			raise RuntimeError( 'network changed since infer(); call infer() again' )

		holders	= [ i for i, c in enumerate(self.cliques) if set(query) <= set(c) ]
		if holders:
			clique	= min( holders, key=lambda i: len(self.cliques[i]) )
			table	= np.einsum( self.belief(clique), [ self.axis[n] for n in self.cliques[clique] ],
								 [ self.axis[n] for n in query ] )
		else:
			table	= self.eliminate( query )

		total	= table.sum()
		if not total > 0.0:
			raise ValueError( f'evidence {self.labelled()} has probability zero' )

		self.results[query]	= table / total
		return self.results[query]

	def potential(self, clique):
		""" A clique's base potential with the evidence homed in it applied
		Arguments
			clique -- Clique index
		"""
		if clique not in self.potentials:
			table	= self.base[clique]
			for node, index in self.evidence.items():
				if self.home[node] == clique:
					axis	= self.cliques[clique].index( node )
					mask	= np.zeros( table.shape[axis] )
					mask[index]	= 1.0
					shape	= [1] * table.ndim
					shape[axis]	= -1
					table	= table * mask.reshape( shape )
			self.potentials[clique]	= table

		return self.potentials[clique]

	def message(self, source, target):
		""" Message from one clique to a neighbour, over their separator
		Arguments
			source -- Sending clique index
			target -- Receiving clique index
		"""
		key		= ( source, target )
		if key not in self.messages:
			operands	= [ self.potential(source), [ self.axis[n] for n in self.cliques[source] ] ]
			for other in self.tree[source]:
				if other != target:
					operands	+= [ self.message(other, source), self.separator(other, source) ]
			self.messages[key]	= np.einsum( *operands, self.separator(source, target) )

		return self.messages[key]

	def separator(self, a, b):
		""" Einsum axes of the nodes two cliques share
		Arguments
			a -- Clique index
			b -- Clique index
		"""
		shared	= set( self.cliques[a] ) & set( self.cliques[b] )
		return [ self.axis[n] for n in self.cliques[a] if n in shared ]

	def belief(self, clique):
		""" Unnormalised joint over a clique's nodes and the evidence
		Arguments
			clique -- Clique index
		"""
		if clique not in self.beliefs:
			operands	= [ self.potential(clique), [ self.axis[n] for n in self.cliques[clique] ] ]
			for other in self.tree[clique]:
				operands	+= [ self.message(other, clique), self.separator(other, clique) ]
			self.beliefs[clique]	= np.einsum( *operands, [ self.axis[n] for n in self.cliques[clique] ] )

		return self.beliefs[clique]

	def eliminate(self, query):
		""" Unnormalised joint over query nodes that share no clique, by one einsum
		over the ancestors of the query and the evidence
		Arguments
			query -- Tuple of node names
		"""
		bn			= self.bn
		evidence	= sorted( self.evidence )
		key			= ( query, tuple(evidence) )
		if key not in self.plans:
			relevant	= bn.ancestors( list(query) + evidence )
			self.plans[key]	= [ n for n in bn.names() if n in relevant ]

		operands	= []
		for n in self.plans[key]:
			operands	+= [ bn.factor(n), [ self.axis[p] for p in bn.parents(n) ] + [ self.axis[n] ] ]
		for n in evidence:
			mask	= np.zeros( bn.cardinality(n) )
			mask[self.evidence[n]]	= 1.0
			operands	+= [ mask, [ self.axis[n] ] ]

		return np.einsum( *operands, [ self.axis[n] for n in query ], optimize='greedy' )

	def labelled(self):
		""" The current evidence as {node: state label}
		"""
		return { n: self.bn.states(n)[i] for n, i in self.evidence.items() }
