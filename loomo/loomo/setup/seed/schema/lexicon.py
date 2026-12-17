"""Shared value vocabulary for the schema-driven generators. NO frappe import.

Deliberately free of any frappe dependency so both consumers can use it:

    loomo.setup.seed.schema.autogen          runtime generator (needs frappe)
    loomo.setup.seed.generate_mock_data      offline file generator (must run without a site)

One source, because two word lists that both decide "what does a generated record look like"
WILL drift, and then the offline file and the runtime generator disagree about the dataset.

## Why a lexicon instead of a counter

Generated values must be readable. `"Path 07b31c"`, `"Prospective Co 3"` and `"{Company} Asset 2"`
are all the same defect — a field name plus a disambiguator — and all three have had to be cleaned
out of this package by hand. Two pools combined by index give len(PLACE) x len(QUALIFIER) = 320
distinct, plausible names, which is far more than any DocType needs, so nothing ever falls back
to a numeric suffix.

Everything here is DETERMINISTIC: index N always yields the same value. That is required, not
cosmetic — re-running a generator must be idempotent against the unique-field guard, and a
dataset whose shape changes every run cannot be verified.
"""

# Per-country pools. Keys MUST match base.SUPPORTED_COUNTRIES ("VN", "US", "JP") — the same
# codes data/<CC>/ uses — so a caller never has to translate between two country vocabularies.
#
# `money_divisor` mirrors base.COUNTRY_CONFIG: every amount in this package is written in the VND
# baseline the seed was originally authored in, because a laptop at 25,000,000 is absurd read as
# USD or JPY. It is duplicated here rather than imported because this module must stay
# frappe-free; base.COUNTRY_CONFIG remains the source of truth for the runtime path.
COUNTRIES = {
    "VN": {
        "place": ["Trường Sơn", "Bạch Đằng", "Hồng Hà", "Cửu Long", "Lam Sơn", "Đông Đô",
                  "Thăng Long", "Phú Mỹ", "An Bình", "Tân Cảng", "Vạn Xuân", "Kim Liên",
                  "Bến Nghé", "Chí Linh", "Hải Vân", "Sông Đà", "Ba Đình", "Mê Linh",
                  "Nhật Tân", "Yên Bái"],
        "qualifier": ["Thương Mại", "Kỹ Thuật", "Dịch Vụ", "Sản Xuất", "Vận Tải", "Xây Dựng",
                      "Công Nghệ", "Phân Phối", "Đầu Tư", "Cơ Khí", "Logistics", "Nông Sản",
                      "Điện Tử", "Hàng Hải", "Xuất Nhập Khẩu", "Tư Vấn"],
        "family": ["Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Vũ", "Đặng", "Bùi", "Đỗ", "Ngô"],
        "given": ["An", "Bình", "Cường", "Dũng", "Hà", "Hùng", "Lan", "Minh", "Nam", "Oanh",
                  "Phương", "Quang", "Sơn", "Thảo", "Trang", "Tuấn"],
        "city": ["Hà Nội", "Hồ Chí Minh", "Đà Nẵng", "Hải Phòng", "Cần Thơ",
                 "Biên Hòa", "Nha Trang", "Huế", "Vũng Tàu", "Bắc Ninh"],
        "street": ["Lê Lợi", "Trần Hưng Đạo", "Nguyễn Huệ", "Hai Bà Trưng", "Lý Thường Kiệt",
                   "Phan Chu Trinh", "Nguyễn Trãi", "Điện Biên Phủ"],
        "phone": "09%08d",
        "money_divisor": 1,
    },
    "US": {
        "place": ["Cedar Ridge", "Lakeside", "Fairview", "Riverton", "Oakmont", "Brookfield",
                  "Summit", "Kingsport", "Redwood", "Harborview", "Stonebridge", "Ashford",
                  "Clearwater", "Northgate", "Silverlake", "Westbrook", "Granite Bay",
                  "Maplewood", "Pinehurst", "Belmont"],
        "qualifier": ["Trading", "Engineering", "Services", "Manufacturing", "Freight",
                      "Construction", "Technologies", "Distribution", "Capital", "Machinery",
                      "Logistics", "Agriculture", "Electronics", "Maritime", "Import Export",
                      "Consulting"],
        "family": ["Anderson", "Bennett", "Carter", "Dawson", "Ellis", "Foster", "Grant",
                   "Harper", "Ingram", "Jenkins"],
        "given": ["Alice", "Brian", "Chloe", "Daniel", "Emma", "Frank", "Grace", "Henry",
                  "Isla", "Jacob", "Karen", "Liam", "Mia", "Noah", "Olivia", "Peter"],
        "city": ["New York", "Chicago", "San Francisco", "Houston", "Seattle",
                 "Boston", "Denver", "Atlanta", "Phoenix", "Portland"],
        "street": ["Main St", "Oak Ave", "Maple Dr", "Cedar Ln", "Park Blvd",
                   "Lake Rd", "Hill St", "Union Ave"],
        "phone": "212%07d",
        "money_divisor": 25400,
    },
    "JP": {
        "place": ["Sakura", "Fujimi", "Midori", "Asahi", "Hikari", "Kaede", "Matsuba",
                  "Tsurumi", "Shirakawa", "Aoba", "Wakaba", "Higashiyama", "Kitano",
                  "Minamino", "Nishimura", "Takasago", "Umeda", "Hoshino", "Kawakami",
                  "Yamanaka"],
        "qualifier": ["Shoji", "Giken", "Service", "Seisakusho", "Unyu", "Kensetsu",
                      "Technologies", "Hanbai", "Toshi", "Kikai", "Logistics", "Nosan",
                      "Denshi", "Kaiun", "Boeki", "Consulting"],
        "family": ["Sato", "Suzuki", "Takahashi", "Tanaka", "Watanabe", "Ito", "Yamamoto",
                   "Nakamura", "Kobayashi", "Kato"],
        "given": ["Akira", "Bunji", "Chiaki", "Daiki", "Emi", "Fumio", "Haruka", "Ichiro",
                  "Junko", "Kenji", "Mai", "Naoki", "Rei", "Sora", "Takumi", "Yuki"],
        "city": ["Tokyo", "Osaka", "Nagoya", "Yokohama", "Fukuoka",
                 "Sapporo", "Kobe", "Kyoto", "Sendai", "Hiroshima"],
        "street": ["Chuo-dori", "Sakura-dori", "Ekimae-dori", "Showa-dori", "Kotto-dori",
                   "Meiji-dori", "Yasukuni-dori", "Aoyama-dori"],
        "phone": "090%07d",
        "money_divisor": 25400 / 157,
    },
}

DEFAULT_COUNTRY = "VN"


def pools(country=DEFAULT_COUNTRY):
    return COUNTRIES.get(str(country or DEFAULT_COUNTRY).upper(), COUNTRIES[DEFAULT_COUNTRY])


# Kept as module-level names so existing callers that imported PLACE/QUALIFIER keep working;
# they are the VN pools, which is the package default.
PLACE = COUNTRIES["VN"]["place"]
QUALIFIER = COUNTRIES["VN"]["qualifier"]
FAMILY = COUNTRIES["VN"]["family"]
GIVEN = COUNTRIES["VN"]["given"]
CITY = COUNTRIES["VN"]["city"]
STREET = COUNTRIES["VN"]["street"]

# Fieldnames that hold a CODE/abbreviation, where a spaced Vietnamese phrase with diacritics is
# wrong — it often fails validation outright (Incoterm caps `code` at 3 characters) or produces
# an unusable autoname.
CODE_FIELDS = {"abbr", "abbreviation", "code", "short_name", "series", "prefix", "symbol"}


def label(index, country=DEFAULT_COUNTRY):
    """A distinct, human-plausible name. Never a bare counter."""
    p = pools(country)
    place = p["place"][index % len(p["place"])]
    qualifier = p["qualifier"][(index // len(p["place"])) % len(p["qualifier"])]
    return "%s %s" % (place, qualifier)


def code(index, max_length=None, country=DEFAULT_COUNTRY):
    """An uppercase code correlated with label(index).

    `max_length` matters: Incoterm rejects anything over 3 characters, and the generator has no
    other way to learn that — the schema does not export field length.
    """
    p = pools(country)
    place = p["place"][index % len(p["place"])]
    qualifier = p["qualifier"][(index // len(p["place"])) % len(p["qualifier"])]
    initials = "".join(word[0] for word in place.split())
    value = ("%s%s" % (initials, qualifier[:2])).upper()
    return value[:max_length] if max_length else value


def person(index, country=DEFAULT_COUNTRY):
    p = pools(country)
    family = p["family"][index % len(p["family"])]
    given = p["given"][(index // len(p["family"])) % len(p["given"])]
    # Vietnamese and Japanese write family name first; English given name first.
    if str(country).upper() == "US":
        return "%s %s" % (given, family)
    return "%s %s" % (family, given)


def email(index, country=DEFAULT_COUNTRY):
    """@example.com ONLY.

    Never a real company domain: demo data must not look like real people.
    """
    return "demo%02d@example.com" % (index + 1)


def phone(index, country=DEFAULT_COUNTRY):
    return pools(country)["phone"] % (1000000 + index)


def city(index, country=DEFAULT_COUNTRY):
    p = pools(country)
    return p["city"][index % len(p["city"])]


def address_line(index, country=DEFAULT_COUNTRY):
    p = pools(country)
    return "%d %s" % (10 + index * 7, p["street"][index % len(p["street"])])


def money(vnd_amount, country=DEFAULT_COUNTRY):
    """Convert a VND-baseline amount to the country's currency.

    Mirrors base.money(): rounded to a natural price point rather than a raw converted value like
    984.25, and always an integer — several callers do int() on these, and JPY has no minor unit.
    """
    divisor = pools(country)["money_divisor"]
    if divisor == 1:
        return int(vnd_amount)
    value = vnd_amount / divisor
    if value < 100:
        return max(1, int(round(value)))
    if value < 10_000:
        return int(round(value / 10) * 10)
    return int(round(value / 100) * 100)
