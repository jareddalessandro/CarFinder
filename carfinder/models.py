from dataclasses import dataclass, field


@dataclass
class Listing:
    vin: str
    year: int | None
    make: str
    model: str
    trim: str
    price: int | None
    miles: int | None
    used: bool
    cpo: bool
    dealer: str = ""
    city: str = ""
    state: str = ""
    zip: str = ""
    lat: float | None = None
    lon: float | None = None
    url: str = ""
    photo: str = ""
    carfax: str = ""                   # history report link, when the dealer provides one
    # Vehicle history from the feed (Carfax-style summary). None = not provided.
    # There's no title-status field, so rebuilt/salvage titles show up here only
    # through their accident record.
    accidents: int | None = None
    owners: int | None = None
    listed_at: str | None = None       # when the source first saw it, if provided
    source: str = "auto.dev"
    # Raw attribute claims from the listing feed.
    listing_drive: str = ""
    listing_fuel: str = ""
    msrp: int | None = None            # base MSRP (no options/destination)
    series: str = ""
    # Filled in by verification / analysis.
    is_hybrid: bool | None = None      # None = unverified
    is_awd: bool | None = None
    notes: list[str] = field(default_factory=list)
    distance: float | None = None
    vin_trim: str = ""
    search: str = ""                   # label of the configured search it matched

    @property
    def condition(self):
        if self.cpo:
            return "cpo"
        return "used" if self.used else "new"

    @property
    def title(self):
        return f"{self.year} {self.make} {self.model} {self.trim}".strip()
