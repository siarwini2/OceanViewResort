"""
Room & Suite content for the Room & Suites page.

Everything the page shows (names, descriptions, specs, photos, "starts from" price)
lives here, so the HTML never has to be edited to change a suite.

PHOTOS: the paths below are relative to /static/. For now they point to the photos
already in static/img. When you export the real suite photos from Figma, put them in
static/img/rooms/ and change the paths (example: "img/rooms/deluxe-1.jpg").

PRICES: "price" is the base ("starts from") rate per night in PHP. Later, the
rule-based dynamic pricing can replace this number (see views.rooms).
"""

# Placeholder photos that already exist in static/img  --------------------------
_BEDROOM = "img/rooms-bedroom.png"
_OCEAN = "img/rooms-ocean-suite.png"

SUITES = [
    {
        "slug": "deluxe",
        "title": "Deluxe",
        "price": 2067,
        "cover": _BEDROOM,
        "hero": _BEDROOM,
        "description": (
            "Relax in our Deluxe Suite, where comfort meets simplicity in a cozy "
            "seaside setting. Enjoy a peaceful ambiance with all the essential "
            "amenities for a pleasant stay. Perfect for guests seeking a refreshing "
            "and budget-friendly escape."
        ),
        "gallery": [_BEDROOM, _OCEAN, _BEDROOM, _OCEAN],
        "specs": [
            ("Guests", "3"),
            ("Views", "Upper beach view"),
            ("Room", "Cozy space with resting area"),
            ("Kitchen & Dining", "Mini refrigerator"),
            ("Room features", "Air condition, flat-screen TV, comfortable bed"),
            ("Bathroom", "Private bathroom, hot & cold shower"),
        ],
    },
    {
        "slug": "executive",
        "title": "Executive",
        "price": 8367,
        "cover": _OCEAN,
        "hero": _OCEAN,
        "description": (
            "Experience comfort and luxury at our Executive Suite, where every stay "
            "comes with a breathtaking view of the sea. Enjoy the soothing sound of "
            "waves and a refreshing ocean breeze right from your private space. "
            "Perfect for a relaxing escape, our suite blends elegance, comfort, and "
            "a true seaside experience."
        ),
        "gallery": [_OCEAN, _BEDROOM, _BEDROOM, _OCEAN],
        "specs": [
            ("Guests", "4"),
            ("Views", "Upper beach view"),
            ("Room", "Cozy space with resting area, sofa, terrace with chairs"),
            ("Kitchen & Dining", "Mini refrigerator, minibar"),
            ("Room features", "Air condition, flat-screen TV, comfortable bed"),
            ("Bathroom", "Dual vanity, rain shower, bathtub"),
        ],
    },
    {
        "slug": "premium-ocean",
        "title": "Premium Ocean",
        "price": 14675,
        "cover": _BEDROOM,
        "hero": _OCEAN,
        "description": (
            "Indulge in elevated luxury at our Premium Ocean Suite, offering "
            "stunning oceanfront views and refined interiors. Wake up to panoramic "
            "seascapes and unwind in a space designed for relaxation and style. "
            "Ideal for guests who want a more exclusive and scenic getaway."
        ),
        "gallery": [_BEDROOM, _OCEAN, _OCEAN, _BEDROOM],
        "specs": [
            ("Guests", "4"),
            ("Views", "Lower beach view"),
            ("Room", "Queen size bed, mini sofa, terrace with chairs"),
            ("Kitchen & Dining", "Mini refrigerator, minibar, dining table"),
            ("Room features", "Air condition, flat-screen TV with satellite, mini closet"),
            ("Bathroom", "Dual vanity, rain shower, bathtub, double sink"),
        ],
    },
    {
        "slug": "presidential",
        "title": "Presidential",
        "price": 22676,
        "cover": _OCEAN,
        "hero": _OCEAN,
        "description": (
            "Discover ultimate luxury in our Presidential Suite, the finest "
            "accommodation in the resort, featuring expansive space, premium "
            "amenities, and unmatched ocean views. Every detail is designed for "
            "indulgence. Perfect for those seeking a truly exceptional and "
            "unforgettable stay."
        ),
        "gallery": [_OCEAN, _OCEAN, _BEDROOM, _BEDROOM],
        "specs": [
            ("Guests", "6"),
            ("Views", "Ground beach view"),
            ("Room", "Queen size bed, sofa, terrace with chairs, mini pool"),
            ("Kitchen & Dining", "Mini refrigerator, minibar, dining table, rest chairs"),
            ("Room features", "Air condition, flat-screen TV with satellite, closet, fan, chandelier"),
            ("Bathroom", "Dual vanity, rain shower, bathtub, double sink"),
        ],
    },
]

# Shown in the "Call us to book" / "Email us to book" pop-ups  ---------------------
CONTACT = {
    "phone_display": "+63 093 3872 990",
    "phone_href": "+630933872990",   # digits only, used for the tel: link
    "email": "oceanviewrsrt@gmail.com",
}
