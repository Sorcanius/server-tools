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

## Model

GTI from Open-Meteo per orientation, with a simple NOCT cell-temperature
correction and configurable static losses/bifacial gain; optional aggregate
MPPT clipping. No AC inverter clipping, storage or curtailment model.
Directional shading, wind-based thermal correction, adaptive calibration and
per-panel output are not implemented in this first version. Use static losses
only as a provisional estimate. Provider may interpolate quarter-hour data.
Weather radiation represents the preceding interval; timestamps are converted
to explicit UTC start/end. Past and partially elapsed intervals are excluded.
Seven local calendar dates including today by default; first date may be partial.
15-minute slots up to approximately 48 hours, then hourly. Midnight splitting
supports fractional timezone offsets and DST. Peak is the highest interval mean,
not instantaneous power. Daily energy is remaining energy for a partial day.

## MQTT / DB

One info event per forecast date at
home/device/server-tools/pv-forecast/info/<fqdn>, QoS 1, no retain.
All chunks share forecast_id and generated_at_utc. intervals is a JSONB array
of start_utc, end_utc, duration_seconds, power_w and energy_wh.
Daily aggregate energy_wh, peak_w, peak_start_utc, complete_day, forecast_date
and provider/model_version are allowlisted. No site or panel metadata is
published (standard server-tools system envelope still applies).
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
