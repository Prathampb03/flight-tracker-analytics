from src.chatbot.airport_reference import resolve_location_codes


def test_resolves_country_aliases_and_airport_codes():
    assert "HND" in resolve_location_codes("Japan")
    assert "KUL" in resolve_location_codes("Malaysia")
    assert "SYD" in resolve_location_codes("Australia")


def test_resolves_city_names_and_airport_codes():
    assert "MEL" in resolve_location_codes("Melbourne")
    assert "HND" in resolve_location_codes("HND")


def test_unknown_location_has_no_airport_codes():
    assert resolve_location_codes("Atlantis") == ()
