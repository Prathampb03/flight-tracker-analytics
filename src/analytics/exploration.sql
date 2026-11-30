SELECT 
    airline_iata,
    COUNT(*) AS flight_count,
    AVG(avg_departure_delay_minutes) AS avg_flight_duration
   FROM  airline_performance
   GROUP BY airline_iata
   ORDER BY flight_count DESC;



