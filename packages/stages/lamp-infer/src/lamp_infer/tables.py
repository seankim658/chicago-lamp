"""The names of the DuckDB tables and views a service date's work builds, in the order built."""

# Both collection dates' bus pings, as compacted.
BUS_PINGS = "bus_pings"
# The service date's bus pings sorted into trips, one row per ping kept.
BUS_TRIP_PINGS = "bus_trip_pings"
