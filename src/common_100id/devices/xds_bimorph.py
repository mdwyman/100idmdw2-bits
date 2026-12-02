"""
PTC10 Programmable Temperature Controller
+++++++++++++++++++++++++++++++++++++++++

The PTC10 is a programmable temperature controller from SRS (Stanford Research
Systems).  The PTC10 is a modular system consisting of a base unit and provision
for addition of add-on boards.

A single, complete ``ophyd.Device`` subclass will not describe all variations
that could be installed. But the add-on boards each allow standardization. Each
installation must build a custom class that matches their hardware
configuration.  The APS USAXS instrument has created a `custom class
<https://github.com/APS-USAXS/ipython-usaxs/blob/master/profile_bluesky/startup/instrument/devices/ptc10_controller.py#L59-L159>`_
based on the `ophyd.PVPositioner` to use their `PTC10` as a temperature
*positioner*.

.. autosummary::

   ~PTC10AioChannel
   ~PTC10RtdChannel
   ~PTC10TcChannel
   ~PTC10PositionerMixin

:see: https://www.thinksrs.com/products/ptc10.html

EXAMPLE::

    from ophyd import PVPositioner

    class MyPTC10(PTC10PositionerMixin, PVPositioner):
        readback = Component(EpicsSignalRO, "2A:temperature", kind="hinted")
        setpoint = Component(EpicsSignalWithRBV, "5A:setPoint", kind="hinted")

        rtd = Component(PTC10RtdChannel, "3A:")
        pid = Component(PTC10AioChannel, "5A:")

    ptc10 = MyPTC10("IOC_PREFIX:ptc10:", name="ptc10")
    ptc10.report_dmov_changes.put(True)  # a diagnostic
    ptc10.tolerance.put(1.0)  # done when |readback-setpoint|<=tolerance
"""

import logging
import weakref

from deprecated.sphinx import versionadded
from ophyd import Component
from ophyd import Device
from ophyd import EpicsSignal
from ophyd import EpicsSignalRO
from ophyd import EpicsSignalWithRBV
from ophyd import Signal

logger = logging.getLogger(__name__)

class XDS24(Device):
	"""
	24-ch XDS High Voltage power supply
	"""

    # How do I get number of channels into this so the set/apply functions
    # can compare incoming list/array to make sure it's the correct size?

    def __init__(
        self,
        prefix: str,
        channels: 
        *args,
        **kwargs,
    ):

        #        self.crls = crls
        #        self.samples = samples
        #
        #        self._pitch1_motor = pitch1_motor
        #        self._yaw1_motor = yaw1_motor
        #        self._x1_motor = x1_motor
        #        self._y1_motor = y1_motor
        #        self._z1_motor = z1_motor
        #
        #        self._pitch2_motor = pitch2_motor
        #        self._yaw2_motor = yaw2_motor
        #        self._x2_motor = x2_motor
        #        self._y2_motor = y2_motor
        #        self._z2_motor = z2_motor

        super().__init__(prefix, *args, **kwargs)


	def setV(self, *args, **kwargs):
		"""
		
		"""
		pass
		
	def applyV(self, *args, **kwargs):
		"""
		
		"""
		pass
		
		
	def setV_applyV(self, *args, **kwargs):
		"""
		
		"""
		self.setV()
		self.applyV()



"""
common_100id.devices.xdshv_creator:
  - name: xdsbimorph
    prefix: "100idPySBL:XDS:"
    labels: ["bimorph", "positioners"]
    channels: 20

"""

def xdshv_creator(
    prefix: str,
    *,    
    name: str = None,
    channels: int = 24,
    **kwargs,
):

	attributes = {}

    for i in channels:
		# add a readback
		pv_sp = 'U'+str(i)+'_SP'
        pv_rbv = 'U'+str(i)+'_SP_MON'
		key_sp = 'U'+str(i)
        attributes[key_sp] = EpicsSignal(write_pv = pv_sp, read_pv = pv_rbv)

	xds_supply = type(name, (XDS24), attributes)

    return xds_supply




