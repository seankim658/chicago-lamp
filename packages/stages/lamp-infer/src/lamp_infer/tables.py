"""The names of the DuckDB tables and views a service date's work builds, in the order built."""

# The bus routes of the date's GTFS version.
GTFS_BUS_ROUTES = "gtfs_bus_routes"
# The stops of the date's GTFS version.
GTFS_STOPS = "gtfs_stops"
# Each bus route direction of the date's GTFS version, named as Bus Tracker names it.
GTFS_BUS_DIRECTIONS = "gtfs_bus_directions"
# Both collection dates' bus pings, as compacted.
BUS_PINGS = "bus_pings"
# The service date's bus pings sorted into trip segments, one row per ping kept.
BUS_TRIP_PINGS = "bus_trip_pings"
# Each trip segment, the pattern it ran on and the definition of it that applies.
BUS_SEGMENT_PATTERNS = "bus_segment_patterns"
# The stops of each pattern definition a segment uses.
BUS_PATTERN_STOPS = "bus_pattern_stops"
# Each trip segment and the journey it belongs to, named by the journey's first ping.
BUS_SEGMENT_JOURNEYS = "bus_segment_journeys"
# When each trip segment arrived at and left each stop it passed, with its route and direction.
BUS_STOP_CROSSINGS = "bus_stop_crossings"
# The headway of each stop crossing's departure, and why it has none when it doesn't.
BUS_HEADWAYS = "bus_headways"
# Each GTFS-Realtime vehicle position that names a trip, from the dates read, once.
GTFSRT_TRIP_POSITIONS = "gtfsrt_trip_positions"
# Each journey's GTFS trip, the date the schedule runs it on, its scheduled start and its
# destination, or why it has none.
BUS_JOURNEY_TRIPS = "bus_journey_trips"
# Each stop time of each matched trip on its GTFS date, as instants, with its scheduled headway.
BUS_TRIP_STOP_TIMES = "bus_trip_stop_times"
# The scheduled times and headway of each stop crossing whose journey's trip stops there.
BUS_CROSSING_STOP_TIMES = "bus_crossing_stop_times"
# The rail routes of the date's GTFS version.
GTFS_RAIL_ROUTES = "gtfs_rail_routes"
# Each platform a rail trip of the version stops at, with its parent station.
GTFS_RAIL_PLATFORMS = "gtfs_rail_platforms"
# Each rail route's platforms that trips of only one direction stop at, with that direction.
GTFS_RAIL_PLATFORM_DIRECTIONS = "gtfs_rail_platform_directions"
# The schedule's name for each direction of a rail route, where it has one name.
GTFS_RAIL_DIRECTIONS = "gtfs_rail_directions"
# Each parent station a rail route's trips stop at.
GTFS_RAIL_ROUTE_STATIONS = "gtfs_rail_route_stations"
# The train pings of the collection dates before, of and after the service date, as compacted.
RAIL_PINGS = "rail_pings"
# The train pings read sorted into trips of every service date, one row per ping kept.
RAIL_TRIP_PINGS = "rail_trip_pings"
# Each arrival of a rail trip at a station, from a change of its next station, with its GTFS IDs.
RAIL_STATION_ARRIVALS = "rail_station_arrivals"
# The headway of each timed rail arrival of the service date, the time since the train before
# it reached the same platform, and why it has none when it doesn't.
RAIL_HEADWAYS = "rail_headways"
# Each rail trip's GTFS trip, the date the schedule runs it on, its scheduled start and its
# destination, or why it has none.
RAIL_TRIP_MATCHES = "rail_trip_matches"
# Each stop time of each matched rail trip on its GTFS date, as instants, with its scheduled
# headway.
RAIL_TRIP_STOP_TIMES = "rail_trip_stop_times"
# The matches and stop times of the rail trips of the next service date, read with the date's
# GTFS version and without scheduled headways.
NEXT_RAIL_TRIP_MATCHES = "next_rail_trip_matches"
NEXT_RAIL_TRIP_STOP_TIMES = "next_rail_trip_stop_times"
