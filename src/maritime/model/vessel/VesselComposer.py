#!/usr/bin/python
# Filename: VesselComposer.py
# Description: Types of vessels and their properties, states and characteristics

from maritime.model.vessel.Vessel import Vessel, Type
from maritime.behavior.vessels.VesselPipeline import VesselPipeline
from cos.behavior.motion.VesselModel import VesselModel
from cos.core.kernel.Context import Context
from cos.core.kernel.Configuration import Configuration
from cos.core.kernel.BootLoader import BootLoader
from cos.core.utilities.ArgList import ArgList
from cos.model.environment.Scales import Scales

import yaml

class VesselComposer:
    def __init__(self ):
         """ Constructor
         """
         return

    def build(self, ctxt:Context, vessel:Vessel, args:ArgList, config ):
        """ Composes a vessel from a profile
        Arguments
        	ctxt -- Simulation context
        	vessel -- Reference to a new vessel to compose
        	args -- List of arguments
        """
        modelfile   = args['ship.model']
        if not modelfile:
            return
        
        filename    = ctxt.sim.config.resolve(modelfile)
        model       = ctxt.sim.fs.read_file_as_bytes(filename)

        modelconfig = self.load_model(ctxt, vessel, model)
        Vessel.check_draught( ctxt, vessel, filename )
        self.load_manifest( vessel, modelconfig )
        self.build_profile(ctxt, vessel, modelconfig)
        VesselPipeline.configure( ctxt, vessel.actor.motion, (modelconfig or {}).get('pipeline'), modelfile, vessel.model )
        VesselComposer.limit_speed( ctxt, vessel, vessel.actor.motion )
        return

    @staticmethod
    def limit_speed(ctxt, vessel:Vessel, b):
        """ Caps the legs of a vessel's trip at the ceiling of its regular speed (Scales.ceiling)
        Arguments
        	ctxt -- Simulation context
        	vessel -- Vessel with its ship model loaded
        	b -- Motion behaviour; only one with a trip is changed
        """
        path    = getattr( b, 'path', None )
        if not path:
            return

        ceiling = Scales.of( ctxt ).ceiling( vessel.model.service_speed )
        capped  = 0
        for leg in path:
            if leg[2][0] > ceiling:
                leg[2][0]   = ceiling
                capped      += 1

        if capped and (ctxt.log is not None):
            ctxt.log.warning( 'Pace', f'{vessel.name}: {capped} leg(s) capped at {ceiling:g} m/s' )
        return

    def build_profile(self, ctxt:Context, vessel:Vessel, modelconfig ):
        """ Builds a vessel from a profile
        Arguments
        	ctxt -- Simulation context
        	vessel -- Vessel object
        	modelconfig -- Model cofiguration
        """
        
        # Add the devices int the profile
        self.add_device( ctxt, vessel, modelconfig['devices'] )
        return

    def load_model(self, ctxt, vessel:Vessel, model):
        """ Loads a vessel model
        Arguments
            ctxt -- Simulation context
            filespec -- File name
        """
        if not model:
            return
        
        vessel.model    = VesselModel()
        config          = vessel.model.load( model )
        vessel.model.displace( vessel.weight )         # The vessel's own weight drives its dynamics
        return config


    @staticmethod
    def load_manifest(vessel:Vessel, modelconfig):
        """ Gives a vessel its ship model's cargo manifest when its own record declares none
        Arguments
        	vessel -- Vessel object
        	modelconfig -- Ship model configuration
        """
        cargo   = getattr( vessel, 'cargo', None )
        if (cargo is None) or (len( cargo ) > 0):
            return

        manifest    = ((modelconfig or {}).get('cargo') or {}).get('manifest') or []
        for c in ([manifest] if isinstance(manifest, str) else manifest):
            cargo.add( str(c) )
        return

    def add_device(self, ctxt:Context, vessel:Vessel, devices ):
        """ Adds a devices to the vessel
        Arguments
        	ctxt -- Simulation context
        	vessel -- Vessel object
        	devices -- List of devices to attach to the vessel
        """
        if devices is None or len(devices) == 0:
            return

        for device in devices:
            name    = device["name"]
            driver  = device["driver"]
            info    = device.get("info", None) 
            data    = device.get("data", None)

            klassname, klass	= BootLoader.load_class(driver)

            dev     = klass( device.get("type", None), name )

            if dev is None:
                ctxt.log.error( 'Vessel.Builder' , f'Failed to create device [{name}] for vessel[{vessel.id}]' )
                continue

            vessel.devices[name]    = dev
        return


if __name__ == "__main__":
	test = VesselComposer()


