#!/usr/bin/python
# Filename: Catalogue.py
# Description: Lists the scenario values (sites, weather, traffic) a cos.ini supports, read from its data

from cos.cluster.runtime.ScenarioGenerator import ScenarioGenerator
from cos.core.kernel.BootLoader import BootLoader
from cos.core.simulation.Actor import Actor
from cos.core.utilities.ArgList import ArgList

import configparser, io, os, sqlite3, yaml

# Stands in for $(WEATHER) while the weather databases are resolved, to find where its value goes
WEATHER_SLOT	= '@@WEATHER@@'
KEYS			= ('SITES', 'WEATHER', 'TRAFFIC')

class Traffic:
	def __init__(self, tags=None, untagged=0, disabled=0, databases=None):
		""" The traffic tags of a site's vessel databases
		Arguments
			tags -- Mapping of tag -> vessels carrying it (a count=N record counts N)
			untagged -- Enabled vessels with no scenario tag, which load in every scenario
			disabled -- Vessels with enabled=0, which never load
			databases -- Vessel databases read
		"""
		self.tags		= dict( sorted((tags or {}).items()) )
		self.untagged	= untagged
		self.disabled	= disabled
		self.databases	= databases or []
		return

	def overlaps(self):
		""" Pairs (short, long) where requesting long also loads short's vessels,
		because the engine matches a tag as a substring of the requested value
		"""
		return [ (a, b) for a in self.tags for b in self.tags if a != b and a in b ]

class Catalogue:
	def __init__(self, inifile:str, environment=None):
		""" Constructor
		Arguments
			inifile -- Path to a cos.ini
			environment -- {KEY: value} overriding its EnvironmentVariables, as coslaunch -environment does
		"""
		self.inifile	= os.path.abspath( inifile )
		self.overrides	= { k.upper(): v for k, v in (environment or {}).items() }

		# coslaunch sets COS_CONFIG to the folder of the cos.ini it loads
		os.environ.setdefault( 'COS_CONFIG', os.path.dirname(self.inifile) )

		with open( self.inifile, 'rt' ) as f:
			self.text	= f.read()

		self.settings	= self.resolve()
		self.site		= ( self.settings.get('COUNTRY'), self.settings.get('LOCATION') )
		self.configdir	= self.settings.get( 'CONFIG' )
		self.cache		= {}
		return

	def resolve(self, values=None):
		""" Resolved Folders and EnvironmentVariables, with the overrides and values applied first
		Arguments
			values -- Further {KEY: value} to set, e.g. another site's COUNTRY and LOCATION
		"""
		parser	= configparser.ConfigParser( inline_comment_prefixes=(';',), interpolation=None )
		parser.optionxform	= str
		parser.read_string( self.text )
		if parser.has_section('EnvironmentVariables') == False:
			parser.add_section( 'EnvironmentVariables' )

		# Replace a key in place, whatever its case in the file, so variables derived from it
		# later in the section (SIMULATION, SCENARIO) see the new value; a new key goes first
		section	= dict( parser.items('EnvironmentVariables', raw=True) )
		changes	= { k.upper(): v for k, v in { **self.overrides, **(values or {}) }.items() }
		names	= { o.upper(): o for o in section }
		head	= { k: v for k, v in changes.items() if k not in names }
		body	= { o: changes.get(o.upper(), v) for o, v in section.items() }
		parser.remove_section( 'EnvironmentVariables' )
		parser.add_section( 'EnvironmentVariables' )
		for k, v in { **head, **body }.items():
			parser.set( 'EnvironmentVariables', k, v )

		out		= io.StringIO()
		parser.write( out )
		return ScenarioGenerator.settings( out.getvalue() )

	def for_site(self, site=None, values=None):
		""" Settings of a site, the cos.ini's own when site is None """
		site	= site or self.site
		return self.resolve( { 'COUNTRY': site[0], 'LOCATION': site[1], **(values or {}) } )

	def sites(self):
		""" (country, location) pairs with both a simulation and a map folder """
		if (self.configdir is None) or (os.path.isdir(os.path.join(self.configdir, 'simulation')) == False):
			return []
		return ScenarioGenerator.sites( self.configdir )

	def incomplete_sites(self):
		""" (country, location, missing) for simulation folders that have no map folder """
		if (self.configdir is None) or (os.path.isdir(os.path.join(self.configdir, 'simulation')) == False):
			return []
		root	= os.path.join( self.configdir, 'simulation' )
		return [ (c, l, 'map') for c in sorted(os.listdir(root)) if os.path.isdir(os.path.join(root, c))
				 for l in sorted(os.listdir(os.path.join(root, c)))
				 if os.path.isdir(os.path.join(root, c, l)) and not os.path.isdir(os.path.join(self.configdir, 'map', c, l)) ]

	def has_site(self, site=None):
		""" Checks the site's simulation and map folders exist """
		settings	= self.for_site( site )
		return all( os.path.isdir(settings.get(k) or '') for k in ('SIMULATION', 'MAP') )

	def modules(self, section:str, key=None, settings=None):
		""" Enabled modules of the YAML files a cos.ini section names
		Arguments
			section -- cos.ini section, e.g. Environment
			key -- One key of that section, e.g. Weather; all its keys when None
			settings -- Resolved variables to read the file names with
		"""
		settings	= settings or self.settings
		parser		= configparser.ConfigParser( inline_comment_prefixes=(';',), interpolation=None )
		parser.optionxform	= str.lower
		parser.read_string( self.text )
		if parser.has_section(section) == False:
			return []

		names	= [ key.lower() ] if key else parser.options( section )
		found	= []
		for name in names:
			if parser.has_option(section, name) == False:
				continue
			path	= ScenarioGenerator.resolve( parser.get(section, name), settings )
			if path not in self.cache:
				try:
					with open( path, 'rt' ) as f:
						data	= yaml.safe_load( f ) or {}
				except (OSError, yaml.YAMLError):
					data	= {}
				self.cache[path]	= (data.get('packages') or {}).get('modules') or []
			found.extend( m for m in self.cache[path] if BootLoader.is_enabled(m) )
		return found

	def weathers(self, site=None):
		""" Weather values the site can run: those for which every database the enabled
		modules of its [Environment] Weather file name exists
		Arguments
			site -- (country, location); the cos.ini's own when None
		"""
		settings	= self.for_site( site, {'WEATHER': WEATHER_SLOT} )
		templates	= [ ScenarioGenerator.resolve(m['database'], settings)
						for m in self.modules('Environment', 'Weather', settings) if m.get('database') ]

		slotted		= [ t for t in templates if WEATHER_SLOT in t ]
		if not slotted:
			# Weather does not choose a database: any value runs if the databases exist
			current	= self.for_site( site ).get( 'WEATHER' )
			ok		= all( os.path.isfile(t) for t in templates )
			return [ current ] if (ok and current) else []

		folders	= { os.path.dirname(t.split(WEATHER_SLOT)[0] + 'x') for t in slotted }
		names	= set()
		for folder in folders:
			if os.path.isdir( folder ):
				names.update( n for n in os.listdir(folder) if os.path.isdir(os.path.join(folder, n)) )

		return sorted( n for n in names
					   if all(os.path.isfile(t.replace(WEATHER_SLOT, n)) for t in templates) )

	def vessel_databases(self, site=None):
		""" Vessel databases the [Actors] modules of the site read """
		settings	= self.for_site( site )
		paths		= []
		for m in self.modules( 'Actors', None, settings ):
			if m.get('database'):
				path	= ScenarioGenerator.resolve( m['database'], settings )
				if path not in paths:
					paths.append( path )
		return paths

	def records(self, site=None):
		""" (settings, enabled) of every vessel the site's databases hold """
		rows	= []
		for path in self.vessel_databases( site ):
			if os.path.isfile(path) == False:
				continue
			con	= sqlite3.connect( f'file:{path}?mode=ro', uri=True )
			try:
				columns	= [ r[1] for r in con.execute('PRAGMA table_info(vessels)') ]
				if 'settings' not in columns:
					continue
				enabled	= 'enabled' if 'enabled' in columns else '1'
				rows.extend( con.execute(f'SELECT settings, {enabled} FROM vessels').fetchall() )
			finally:
				con.close()
		return rows

	@staticmethod
	def size(args:ArgList):
		""" Vessels a record stands for: N with count=N, else 1 """
		try:
			return max( 1, int(args['count'] or 1) )
		except ValueError:
			return 1

	def traffic(self, site=None):
		""" The scenario tags of the site's vessels
		Arguments
			site -- (country, location); the cos.ini's own when None
		"""
		tags, untagged, disabled	= {}, 0, 0
		for settings, enabled in self.records( site ):
			args	= Catalogue.args( settings )
			n		= Catalogue.size( args )
			if enabled in (0, '0'):
				disabled	+= n
				continue
			if args['scenario'] is None:
				untagged	+= n
				continue
			for tag in args['scenario'].split(','):
				if tag:
					tags[tag]	= tags.get(tag, 0) + n
		return Traffic( tags, untagged, disabled, self.vessel_databases(site) )

	@staticmethod
	def args(settings):
		""" ArgList of a settings column, skipping words that are not key=value """
		return ArgList( ' '.join(w for w in (settings or '').split() if '=' in w) or None )

	def loads(self, traffic:str, site=None):
		""" Vessels a TRAFFIC value loads, by the engine's own rule (Actor.match_scanario)
		Arguments
			traffic -- A TRAFFIC value, e.g. 'ldta,fleet'
			site -- (country, location); the cos.ini's own when None
		Returns
			(tagged, untagged) vessel counts
		"""
		tagged, untagged	= 0, 0
		for settings, enabled in self.records( site ):
			if enabled in (0, '0'):
				continue
			args	= Catalogue.args( settings )
			if args['scenario'] is None:
				untagged	+= Catalogue.size( args )
			elif Actor.match_scanario( args, {'scenario': traffic} ):
				tagged		+= Catalogue.size( args )
		return tagged, untagged

	def check(self):
		""" Problems with the cos.ini's current site, WEATHER and TRAFFIC; empty when it can run """
		problems	= []
		site		= f'{self.site[0]}/{self.site[1]}'
		if self.has_site() == False:
			return [ f'site {site} has no simulation or map folder' ]

		weather		= self.settings.get( 'WEATHER' )
		weathers	= self.weathers()
		if not weathers:
			problems.append( f'site {site} has no runnable weather' )
		elif weather not in weathers:
			problems.append( f'WEATHER={weather} is not available at {site}' )

		traffic		= self.settings.get( 'TRAFFIC' ) or ''
		for value in [ v for v in traffic.split(',') if v ]:
			if self.loads(value)[0] == 0:
				problems.append( f'TRAFFIC value {value} loads no tagged vessel at {site}' )
		return problems

	def report(self, keys=KEYS):
		""" Text listing the requested keys, as coslaunch -list prints it
		Arguments
			keys -- Any of SITES, WEATHER, TRAFFIC
		"""
		keys	= [ k.upper() for k in keys ]
		unknown	= [ k for k in keys if k not in KEYS ]
		if unknown:
			raise ValueError( f'unknown -list key(s) {",".join(unknown)}; use {",".join(KEYS)}' )

		site	= f'{self.site[0]}/{self.site[1]}'
		lines	= [ f'cos.ini   {self.inifile}' ]
		for k, v in self.overrides.items():
			lines.append( f'override  {k}={v}' )
		lines.append( f'site      {site}' + ('' if self.has_site() else '   (no simulation or map folder)') )

		if 'SITES' in keys:
			sites	= self.sites()
			lines.append( f'SITES     {len(sites)}' )
			for s in sites:
				w	= self.weathers( s )
				t	= self.traffic( s )
				mark	= '*' if s == self.site else ' '
				lines.append( f'        {mark} {s[0]+"/"+s[1]:24} weather {len(w):2}  traffic {len(t.tags):2}'
							  + ('' if w else '   (no runnable weather)') )
			for c, l, missing in self.incomplete_sites():
				lines.append( f'          {c+"/"+l:24} not runnable: no {missing} folder' )

		if 'WEATHER' in keys:
			current	= self.settings.get( 'WEATHER' )
			values	= self.weathers()
			lines.append( 'WEATHER   ' + (' '.join(v + ('*' if v == current else '') for v in values) or '(none)') )

		if 'TRAFFIC' in keys:
			current	= [ v for v in (self.settings.get('TRAFFIC') or '').split(',') if v ]
			t		= self.traffic()
			words	= [ f'{tag}{"*" if tag in current else ""}({n})' for tag, n in t.tags.items() ]
			lines.extend( Catalogue.wrap('TRAFFIC   ', words or ['(none)']) )
			lines.append( f'          untagged, in every scenario: {t.untagged}   disabled: {t.disabled}' )
			for a, b in t.overlaps():
				lines.append( f'          note: TRAFFIC={b} also loads the vessels tagged {a} (substring match)' )

		if self.has_site():
			tagged, untagged	= self.loads( self.settings.get('TRAFFIC') or '' )
			lines.append( f'current   WEATHER={self.settings.get("WEATHER")} TRAFFIC={self.settings.get("TRAFFIC")} '
						  f'loads {tagged + untagged} vessels ({tagged} tagged, {untagged} untagged)' )
		for p in self.check():
			lines.append( f'problem   {p}' )
		return '\n'.join( lines )

	@staticmethod
	def wrap(head:str, words, width=100):
		""" Lines of words after a heading, indented under it """
		lines, line	= [], head
		for w in words:
			if len(line) + len(w) + 1 > width and line.strip() != head.strip():
				lines.append( line.rstrip() )
				line	= ' ' * len(head)
			line	+= w + ' '
		lines.append( line.rstrip() )
		return lines

if __name__ == "__main__":
	import sys
	print( Catalogue(sys.argv[1]).report() )
