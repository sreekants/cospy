#!/usr/bin/python
# Filename: main.py
# Description: Main entry for COSLaunch application

import os, shutil, getopt, sys
import os.path

from app import COSLaunch

IMAGE=None
CONFIG=None
PORT=None
BRIDGE=None
ENVIRONMENT={}

def get_app_info():
	return {
		"executable": "coslaunch.py",
		"name"		: "COS Simulation Operating system",
		"version"	: "Version: 1.0 [07 Mar 2018]",
		"usage"		:[ 	"[-h][-?][-i image][-c|-config path/to/cos.ini][-p|-port port][-b|-bridge port][-e|-environment \"KEY=value:...\"]"
					],
					
		"help"		:[
			    ["h"		, ["Print help.", usage]],
			    ["?"		, ["Print help.", usage]],
			    ["i"		, ["Set the image.", set_image]],
			    ["c"		, ["Path to cos.ini (optional).", set_config]],
			    ["config"	, ["Same as -c.", set_config]],
			    ["p"		, ["RPC port (optional, IPC uses port+1).", set_port]],
			    ["port"		, ["Same as -p.", set_port]],
			    ["b"		, ["Bridge display HTTP port (optional, overrides network.yaml).", set_bridge]],
			    ["bridge"	, ["Same as -b.", set_bridge]],
			    ["e"		, ["Override cos.ini EnvironmentVariables, e.g. \"TRAFFIC=ldta:WEATHER=clearsky\".", set_environment]],
			    ["environment"	, ["Same as -e.", set_environment]],
			    ["image"	, ["Code directory.", None]]
				]		
		}
	

def preamble():
	Format	= "name,version,copyright"
	AppInfo	= get_app_info()
	
	# Print header
	for attr in Format.split(','):
		if AppInfo.get(attr):
			print( AppInfo[attr] )

def usage():
	Format	= "name,version,copyright,website"
	AppInfo	= get_app_info()
	
	# Print header
	for attr in Format.split(','):
		if AppInfo.get(attr):
			print( AppInfo[attr] )

	# Print usage			
	print("\nUsage:\n    {}\t{}\n\nOptions:".format(
					AppInfo['executable'], 	
					"\n\t\t".join(AppInfo["usage"])) )

	# Pring argument description			
	for help in AppInfo["help"]:
		if len(help[0]) <= 3:
			indent	= '\t\t'
		else:
			indent	= '\t'
		
		print( "    {}{}{}".format(help[0], indent, help[1][0]) )
	
	sys.exit(0)		    
	return

def set_image(path):
	global IMAGE
	IMAGE	= path
	if os.path.isfile(IMAGE) == False:
		print( f'[{IMAGE}] is not an image file.')
		sys.exit(-1)
	return

def set_config(path):
	global CONFIG
	if os.path.isfile(path) == False:
		print( f'[{path}] is not a configuration file.')
		sys.exit(-1)
	CONFIG	= os.path.abspath(path)
	return

def set_port(port):
	global PORT
	if port.isdigit() == False or not (0 < int(port) < 65535):
		print( f'[{port}] is not a valid port.')
		sys.exit(-1)
	PORT	= int(port)
	return

def set_bridge(port):
	global BRIDGE
	if port.isdigit() == False or not (0 < int(port) < 65535):
		print( f'[{port}] is not a valid port.')
		sys.exit(-1)
	BRIDGE	= int(port)
	return

def set_environment(text):
	global ENVIRONMENT
	# Settings are separated by ':' since values such as TRAFFIC=ldta,fleet contain commas
	for item in text.split(':'):
		key, sep, value	= item.partition('=')
		key	= key.strip().upper()
		if not sep or not key or not value.strip():
			print( f'[{item}] is not a KEY=value environment setting.')
			sys.exit(-1)
		ENVIRONMENT[key]	= value.strip()

	if 'PACE' in ENVIRONMENT:		# Checked here: a bad pace would otherwise leave the server running without a world
		from cos.model.environment.Scales import PACE_MAX
		try:
			pace	= float( ENVIRONMENT['PACE'] )
		except ValueError:
			pace	= 0.0
		if not (0 < pace <= PACE_MAX):
			print( f'PACE={ENVIRONMENT["PACE"]} must be a number in (0, {PACE_MAX:g}].')
			sys.exit(-1)
	return

def normalize_argv(argv):
	""" getopt does not support single-dash long options, so map
	-config/-image/-port/-environment/-help to their --long equivalents.
	"""
	longopts	= ['config', 'image', 'port', 'bridge', 'environment', 'help']
	return [ '-' + a if a.split('=')[0][1:] in longopts else a for a in argv ]

def main():
	try:
		opts, args = getopt.getopt(normalize_argv(sys.argv[1:]), "h?i:c:p:b:e:d", ["help", "image=", "config=", "port=", "bridge=", "environment="])
	except getopt.GetoptError:
		usage()
		sys.exit(2)
	for opt, arg in opts:
		if opt in ("-h", "-?", "--help"):
			usage()                     
			sys.exit()                  
		elif opt in ("-i", "--image"):
			set_image(arg)
		elif opt in ("-c", "--config"):
			set_config(arg)
		elif opt in ("-p", "--port"):
			set_port(arg)
		elif opt in ("-b", "--bridge"):
			set_bridge(arg)
		elif opt in ("-e", "--environment"):
			set_environment(arg)
		elif opt == '-d':
			global _debug               
			_debug = 1                  

	preamble()
	theApp = COSLaunch()
	theApp.run( args, get_app_info(), {
			'image' : IMAGE,
			'config': CONFIG,
			'port'	: PORT,
			'bridge_port': BRIDGE,
			'environment': ENVIRONMENT
			})
	

if __name__ == "__main__": 
    main()	
