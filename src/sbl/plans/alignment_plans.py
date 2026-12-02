"""
Alignment plans
+++++++++++++++++++++++++++++++++++++++

.. autosummary::

   ~lineup_ad
   ~edge_align_ad
"""

import datetime
import logging
import sys

import numpy as np
import pyRestTable
from scipy.optimize import curve_fit
from scipy.special import erf

from bluesky import plan_stubs as bps
from bluesky import plans as bp
from bluesky import preprocessors as bpp
from bluesky.callbacks.fitting import PeakStats
from ophyd import Component
from ophyd import Device
from ophyd import Signal
from ophyd.scaler import ScalerCH
from ophyd.scaler import ScalerChannel

from apstools import utils
from apstools.plans.doc_run import write_stream

from ..devices.adplugin_support import prepare_STATS

logger = logging.getLogger(__name__)
MAIN = sys.modules["__main__"]

def edge_align_ad(detectors, mover, start, end, points, adplugin = {"stats_n" : 1, "stat": "total"}, cat=None, md={}):
    """
    Align to the edge given mover & detector data, relative to absolute position.

    This plan can be used in the queueserver, Jupyter notebooks, and IPython
    consoles.

    PARAMETERS
    ----------
    detectors *Readable* or [*Readable*]:
        Detector object or list of detector objects (each is a Device or
        Signal).

    mover *Movable*:
        Mover object, such as motor or other positioner.

    start *float*:
        Starting point for the scan. This is an absolute motor location.

    end *float*:
        Ending point for the scan. This is an absolute motor location.

    points *int*:
        Number of points in the scan.

   adplugin *dict*:
        Which stats plugin/signal to use in matching erf to

    cat *databroker.temp().v2*:
        Catalog where bluesky data is saved and can be retrieved from.

    md *dict*:
        User-supplied metadata for this scan.
    """

    def guess_erf_params(x_data, y_data):
        """
        Provide an initial guess for the parameters of an error function.

        Parameters
        ----------
        x_data : A numpy array of the values on the x_axis
        y_data : A numpy array of the values on the y_axis

        Returns
        -------
        guess : dict
            A dictionary containing the guessed parameters 'low_y_data', 'high_y_data', 'width', and 'midpoint'.
        """

        # Sort data to make finding the mid-point easier and to assist in other estimations
        y_data_sorted = np.sort(y_data)
        x_data_sorted = np.sort(x_data)

        # Estimate low and high as the first and last elements (assuming sorted data)
        low_y_data = np.min(y_data_sorted)
        high_y_data = np.max(y_data_sorted)

        low_x_data = np.min(x_data_sorted)
        high_x_data = np.max(x_data_sorted)

        # Estimate width as a fraction of the range. This is very arbitrary and might need tuning!
        # This is a guess and might need adjustment based on your data's characteristics.
        width = (high_x_data - low_x_data) / 10

        # Estimate the midpoint of the x values
        midpoint = x_data[int(len(x_data) / 2)]

        return [low_y_data, high_y_data, width, midpoint]

    def erf_model(x, low, high, width, midpoint):
        """
        Create error function for fitting and simulation

        Parameters
        ----------
        x       :   input upon which error function is evaluated
        low     :   min value of error function
        high    :   max value of error function
        width   :   "spread" of error function transition region
        midpoint:   location of error function's "center"
        """
        return (high - low) * 0.5 * (1 - erf((x - midpoint) / width)) + low

    if not isinstance(detectors, (tuple, list)):
        detectors = [detectors]

    if not isinstance(adplugin["stat"], (tuple, list)):
        adplugin["stat"] = [adplugin["stat"]]


    _md = dict(purpose="edge_align")
    _md.update(md or {})

    prepare_STATS(detectors[0], STATS_num=adplugin["stats_n"], BEC=adplugin["stat"], read_attrs=adplugin["stat"])

    uid = yield from bp.scan(detectors, mover, start, end, points, md=_md)
    cat = cat or utils.getCatalog()
    run = cat[uid]  # return uids
    ds = run.primary.read()

    x = ds[mover.name]
    y_signal_name = detectors[0].name+'_stats'+str(adplugin["stats_n"])+'_'+adplugin["stat"][0]
    y = ds[y_signal_name]

    try:
        initial_guess = guess_erf_params(x, y)
        popt, pcov = curve_fit(erf_model, x, y, p0=initial_guess)
        if pcov[3, 3] != np.inf:
            print("Significant signal change detected; motor moving to detected edge.")
            yield from bps.mv(mover, popt[3])
        else:
            raise Exception
    except Exception as reason:
        print(f"reason: {reason}")
        print("No significant signal change detected; motor movement skipped.")


def lineup_ad(
    # fmt: off
    detectors,
    mover,
    rel_start,
    rel_end,
    points,
    peak_factor=1.5,
    width_factor=0.8,
    feature="centroid",
    nscans=2,
    signal_stats=None,
    reporting=None,
    md={},
    # fmt: on
):
    """
    Lineup and center a given mover, relative to the current position.

    Step scan ``mover`` and measure ``detectors`` at each step. Peak analysis is
    based on data collected during the scan for the **first** detector (in the
    list of ``detectors``) *vs.* ``mover``.  If a peak is detected, move the
    ``mover`` to the feature position (default is ``"centroid"``). If
    ``nscans>1``, adjust the scan range based on the apparent FWHM and rescan.
    At most, a total of ``nscans`` will be run.

    If unable to identify a peak, ``lineup2()`` returns ``mover`` to its
    original position and returns (no more rescans).  If ``lineup2()`` fails to
    identify a peak that you can observe, consider re-running with increased
    ``points``, changed range(``rel_start`` and ``rel_end``), and/or changed
    terms (``peak_factor`` and ``width_factor``).

    Increase ``nscans`` for additional fine-tuning of the ``centroid`` and
    ``fwhm`` parameters.  It is probably not necessary to set ``nscans>5``.

    .. index:: Bluesky Plan; lineup2; lineup

    This plan can be used in the queueserver, Jupyter notebooks, and IPython
    consoles.  It does not require the bluesky BestEffortCallback.  Instead, it
    uses *numpy*  [#numpy]_ to compute statistics for each signal in a 1-D
    scan.

    - New in release 1.6.18.
    - Changed from PySumReg to numpy in release 1.7.2.

    .. rubric::  PARAMETERS

    detectors *Readable* or [*Readable*]:
        Detector object or list of detector objects (each is a Device or
        Signal). If a list, the first Signal will be used for alignment.

    mover *Movable*:
        Mover object, such as motor or other positioner.

    rel_start *float*:
        Starting point for the scan, relative to the current mover position.

    rel_end *float*:
        Ending point for the scan, relative to the current mover position.

    points *int*:
        Number of points in the scan.

    peak_factor *float* :
        peak maximum must be greater than ``peak_factor*minimum`` (default: 2.5)

    width_factor *float* :
        fwhm must be less than ``width_factor*plot_range`` (default: 0.8)

    feature *str*:
        Use this statistical measure (default: centroid) to set the mover
        position after a peak has been found.  Must be one of these values:

        ==========  ====================
        feature     description
        ==========  ====================
        centroid    center of mass
        x_at_max_y  x location of y maximum
        x_at_min_y  x location of y minimum
        ==========  ====================

        Statistical analysis provided by *numpy*.  [#numpy]_
        (Previous versions used *PySumReg*.  [#pysumreg]_)

        .. [#numpy] https://numpy.org/
        .. [#pysumreg] https://prjemian.github.io/pysumreg/latest/

    nscans *int*:
        Number of scans.  (default: 2)  Scanning will stop if any scan cannot
        find a peak.

    signal_stats *object*:
        Caller could provide an object of
        :class:`~apstools.callbacks.scan_signal_statistics.SignalStatsCallback`.

        When ``signal_stats`` is not provided, this function will search for the
        ``signal_stats`` signal in the global (``__main__``) namespace. If not
        still found, a new ``signal_stats`` will be created and then added to
        the global namespace.

        Results of the analysis are available in ``signal_stats.analysis``.  The
        data used for the analysis are available in ``signal_stats._data``. The
        PySumReg analysis remains available (for now)
        in ``signal_stats._registers``.

    md *dict*:
        User-supplied metadata for this scan.

    ----

    In addition to the many keys provided in `signal_stats.analysis` by
    :class:`~apstools.callbacks.scan_signal_statistics.SignalStatsCallback`,
    this plan adds two keys as follows:

    .. rubric::  Keys added to signal_stats.analysis dictionary

    success : bool
        Did ``lineup2()`` identify a peak and set the mover to its value?

    reason : [str]
        If ``success=False``, this is a list of the reasons why ``lineup2()``
        did not identify a peak.
    """
    from apstools.callbacks import SignalStatsCallback
    from apstools import utils

    if not isinstance(detectors, (tuple, list)):
        detectors = [detectors]

    _md = dict(purpose="alignment")
    _md.update(md or {})

    # Do not move the positioner outside the limits of the first scan.
    try:
        m_pos = mover.position
    except AttributeError:
        m_pos = mover.get()
    m_lo = m_pos + rel_start
    m_hi = m_pos + rel_end

    if signal_stats is None:
        # Print report() when stop document is received.
        if "signal_stats" in dir(MAIN):
            # get from __main__ namespace
            signal_stats = getattr(MAIN, "signal_stats")
        else:
            signal_stats = SignalStatsCallback()
            # Add signal_stats to __main__ namespace.  Users have requested
            # a way to determine if a lineup failed and why.
            setattr(MAIN, "signal_stats", signal_stats)
        signal_stats.reporting = True if reporting is None else reporting
    else:
        # Do not print report() when stop document is received.
        signal_stats.reporting = False if reporting is None else reporting

    # Allow for feature to be defined using a name from PeakStats.
    xref_PeakStats = {
        "com": "centroid",
        "cen": "x_at_max_y",
        "max": "x_at_max_y",
        "min": "x_at_min_y",
    }
    # translate from PeakStats feature to SignalStats
    feature = xref_PeakStats.get(feature, feature)

    def find_peak_position():
        """Return the X value of the specified 'feature'."""
        stats = signal_stats.analysis
        logging.debug("stats: %s", stats)
        peak_is_strong = strong_peak(stats)
        peak_too_wide = too_wide(stats)
        peak_width_zero = stats.fwhm == 0
        peak_sigma_zero = stats.get("sigma", 0) == 0
        findings = [
            peak_is_strong,
            not peak_too_wide,
            not peak_width_zero,
            not peak_sigma_zero,
        ]
        if all(findings):
            stats["success"] = True
            return getattr(stats, feature)

        # Save these into stats for the caller to find.
        stats["success"] = False
        stats["reasons"] = []
        if not peak_is_strong:
            stats["reasons"].append("No strong peak found.")
        if peak_too_wide:
            stats["reasons"].append("Peak is too wide.")
        if peak_width_zero:
            stats["reasons"].append("FWHM is zero.")
        if peak_sigma_zero:
            stats["reasons"].append("Computed peak sigma is zero.")
        print(" ".join(stats["reasons"]))
        logger.debug("No peak found.  Reasons: %s", stats["reasons"])
        logger.debug("stats: %s", stats)

    def strong_peak(stats) -> bool:
        """Determine if the peak is strong."""
        try:
            denominator = stats.mean_y - stats.min_y
            if denominator == 0:
                raise ZeroDivisionError()
            return abs((stats.max_y - stats.min_y) / denominator) > peak_factor
        except (AttributeError, ZeroDivisionError):
            return False

    def too_wide(stats):
        """Does the measured peak width fill the full range of X?"""
        fallback_errors = (
            AttributeError,  # no statistics available
            ValueError,  # math domain error: variance<0 (noise, no clear peak)
            ZeroDivisionError,  # not enough samples
        )
        try:
            return stats.fwhm > width_factor * (stats.max_x - stats.min_x)
        except fallback_errors as reason:
            logger.warning("Cannot detect width: %s", reason)
            logger.debug("Statistics: %s", stats)
            return True

    if "plan_name" not in _md:
        _md["plan_name"] = "lineup2"

    @bpp.subs_decorator(signal_stats.receiver)
    def _inner():
        """Run the scan, collecting statistics at each step."""
        # TODO: save signal stats into separate stream
        yield from bp.rel_scan(detectors, mover, rel_start, rel_end, points, md=_md)

    while nscans > 0:  # allow for repeated scans
        yield from _inner()  # Run the scan.
        nscans -= 1

        target = find_peak_position()
        if target is None:
            nscans = 0  # Nothing found, no point scanning again.
            yield from bps.mv(mover, m_pos)  # back to starting position
            logger.debug("Moved %s to %s: %f", mover.name, "original position", m_pos)
        else:
            # Maintain absolute range: m_lo <= target <= m_hi
            target = min(max(m_lo, target), m_hi)
            yield from bps.mv(mover, target)  # Move to the feature position.
            logger.info("Moved %s to %s: %f", mover.name, feature, target)

            if nscans > 0:
                # move the end points for the next scan
                offset = 2 * signal_stats.analysis.fwhm
                # Can't move outside absolute range of m_lo..m_hi
                rel_start = max(m_lo - target, -offset)
                rel_end = min(m_hi - target, offset)

    if signal_stats.reporting:  # Final report
        signal_stats.report()

# -----------------------------------------------------------------------------
# :author:    BCDA
# :copyright: (c) 2017-2025, UChicago Argonne, LLC
#
# Distributed under the terms of the Argonne National Laboratory Open Source License.
#
# The full license is in the file LICENSE.txt, distributed with this software.
# -----------------------------------------------------------------------------
