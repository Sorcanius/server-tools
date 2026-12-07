# PV forecast

Generic optional scheduled job; disabled until local group opt-in. Uses the
Open-Meteo forecast API (private non-commercial use under its applicable terms).
Only site coordinates and the orientation needed for GTI requests are sent to
the provider. No credentials, address or site profile are stored in Git.

## Configuration

The dispatcher reconciles the local file
/etc/server-tools/jobs/pv-forecast/config.conf using lib/config.py.
It is root:server-tools 0640. Uncomment and fill latitude, longitude, timezone
(IANA) and panels locally. panels is a single-line JSON array, each object
requires wp (DC STC watt peak), azimuth_deg (geographic north=0, clockwise),
tilt_deg (horizontal=0). Optional panel keys: loss_factor (0..1, default 1),
bifacial_gain (0..1, default 0), temperature_coefficient (per degree C,
default -0.004), noct_c (default 45), mppt (must reference a key in
mppt_limits). mppt_limits is a JSON object mapping arbitrary local input IDs
to DC input ceilings in watts. Multiple identical panels can be listed.
Limit: 256 panels, 16 distinct orientations. No sample personal profile.

forecast_intervals is a single-line JSON array, one interval length in
seconds per local calendar date, starting today. Default:
[3600,3600,3600,3600,3600,3600,3600,3600,3600,3600] (ten dates).
Example: [300,600,900,1800,3600,7200] (six dates).
Use 1..14 entries; each must be an integer in 300..86400 dividing 86400.
The 14-day cap leaves two days of padding within the provider's 16-day
forecast limit for UTC boundaries and preceding-interval radiation labels.
The old forecast_days and short_hours settings are deprecated by normal
configuration reconciliation; re-express any intended local override
in forecast_intervals. No automatic conversion is attempted.

## Model

GTI from Open-Meteo per orientation, with a simple NOCT cell-temperature
correction and configurable static losses/bifacial gain; optional aggregate
MPPT clipping. No AC inverter clipping, storage or curtailment model.
Directional shading, wind-based thermal correction, adaptive calibration and
individual panel output are not implemented. Orientation-level diagnostics are
available but do not change the power calculation. Use static losses
only as a provisional estimate. Provider may interpolate quarter-hour data.
Weather radiation represents the preceding interval; timestamps are converted
to explicit UTC start/end. Past and partially elapsed intervals are excluded.
Ten local calendar dates including today by default. Each date starts its
own output grid at local midnight and uses its configured interval length;
already started slots are omitted. If no future slot remains today, no chunk
for today is emitted. DST days contain 23 or 25 hours in typical DST zones;
a final slot may be shortened at midnight. Sub-hour output uses quarter-hour
weather data within the first approximately 48 hours and hourly data later.
The source resolution is independent of the output resolution: shorter
output slots apportion the source interval's modeled mean power, not new
weather predictions. Longer slots integrate modeled source power by elapsed
seconds; power_w is the resulting interval mean. Hourly or coarser output
uses hourly weather data. Energy is conserved by overlap weighting before
rounding (Wh to 3 decimals per slot). Model version gti-noct-v2 identifies
this change. Peak is the highest output interval mean, not instantaneous power.
Daily energy is remaining energy for a partial day.

## MQTT / DB

One info event per forecast date at
home/device/server-tools/pv-forecast/info/<fqdn>, QoS 1, no retain.
All chunks share forecast_id and generated_at_utc. intervals is a JSONB array
of start_utc, end_utc, duration_seconds, power_w and energy_wh.
Daily aggregate energy_wh, peak_w, peak_start_utc, complete_day, forecast_date
and provider/model_version are allowlisted. The DB V3 projection serializes
intervals as JSON text; existing consumers can continue to read the old keys.

Additive interval diagnostics (no change to model_version or power model):
- sun_azimuth_deg (true north=0, east=90, south=180) and sun_elevation_deg
  are approximate geometric solar coordinates at the UTC interval midpoint.
  NOAA fractional-year equations, no atmospheric refraction or shading.
  Negative elevation is retained; azimuth is null at the geometric singularity.
- shortwave_radiation_w_m2 (GHI), direct_radiation_w_m2 (horizontal direct),
  diffuse_radiation_w_m2 (DHI), direct_normal_irradiance_w_m2 (DNI),
  temperature_2m_c and cloud_cover_percent use the same source intervals and
  overlap weighting as power. Temperature and cloud cover are instantaneous
  provider samples at the source end, treated as representative of that
  interval, not independently calculated interval means. Common weather is
  taken from the first sorted orientation response. Missing optional data
  remains null (also when any part of an output interval is missing).
- power_before_mppt_w and mppt_clipping_w expose the DC calculation before
  limits and the modeled amount clipped.
- orientations lists one entry per distinct effective (tilt, azimuth), sorted
  ascending by that pair, with a one-based orientation_index. Flat modules
  use the existing canonical azimuth=180. Each entry contains gti_w_m2,
  cell_temperature_c, temperature_factor, power_before_mppt_w and
  power_after_mppt_w. Cell temperature and factor are weighted by panel Wp
  within each orientation, then by elapsed seconds. Cell temperature is the
  NOCT estimate even when correction is disabled; the applied factor is then
  1. Shared MPPT clipping is allocated proportionally to each orientation's
  modeled input power within that MPPT. Power figures are means, not peaks.
  The sum of orientation outputs equals interval power within rounding.
No raw coordinates, local MPPT identifiers or module profile are published.
The index can be matched against the local configuration; it may change
if the set of orientations changes. Solar positions can indirectly reveal
location information, so protect access to the MQTT and DB data.
Sources: https://gml.noaa.gov/grad/solcalc/solareqns.PDF and
https://open-meteo.com/en/docs.
MQTT delivery uses stdin rather than command-line arguments for large JSON.
Actual broker message limits and storage overhead must be checked on rollout.
Consumers should replace a displayed day only with a newer complete chunk;
a failed publish can leave only some days updated. No forecast values are
published if weather calculation fails. A new job run refreshes the snapshot;
no replay queue yet. Errors use the existing error category.

Run as server-tools via scheduler every 30 minutes, timeout 900 s.
Enable pv-forecast in /etc/server-tools/scheduler/scheduler-groups.conf only
on the selected host, after setting the local profile and testing manually.
Manual dry run (no MQTT):
sudo -u server-tools /usr/bin/python3 -I /opt/server-tools/jobs/pv-forecast/forecast.py forecast
Manual real publish:
sudo -u server-tools /opt/server-tools/jobs/pv-forecast/run.sh

Offline tests: python3 -B tests/pv-forecast.py; bash tests/mqtt-contract.sh.
Node-RED/TimescaleDB rollout and live provider validation are separate steps.
