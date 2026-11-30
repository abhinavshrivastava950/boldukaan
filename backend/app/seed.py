"""Demo shop: a neighbourhood kirana with a realistic shelf and khata.

Prices are typical small-town retail prices (Nov 2026) and are only demo data.
"""

from __future__ import annotations

SHOP = {"name": "Gupta General Store", "owner": "Rakesh Gupta"}

# unit: what the price is per (kg, litre, packet, piece).
# pack_size/pack_unit: how much one packet holds, so "250 gram chai patti"
# becomes 1 packet and "ek litre doodh" becomes 2 half-litre packets.
PRODUCTS = [
    # name, name_hi, unit, price, stock, reorder, pack_size, pack_unit, aliases
    ("Aata", "आटा", "kg", 45, 38, 10, None, None, ["atta", "gehun ka aata", "gehu aata", "flour", "आटा"]),
    ("Cheeni", "चीनी", "kg", 44, 22, 8, None, None, ["chini", "shakkar", "sugar", "शक्कर", "शुगर"]),
    ("Chawal", "चावल", "kg", 60, 30, 10, None, None, ["chaawal", "rice", "basmati", "राइस"]),
    ("Toor Dal", "अरहर दाल", "kg", 140, 12, 5, None, None, ["toor daal", "arhar dal", "arhar daal", "dal", "daal", "तुअर दाल", "दाल"]),
    ("Moong Dal", "मूंग दाल", "kg", 120, 9, 5, None, None, ["moong daal", "mung dal", "मूंग की दाल"]),
    ("Besan", "बेसन", "kg", 90, 7, 4, None, None, ["chana atta", "gram flour"]),
    ("Poha", "पोहा", "kg", 60, 6, 4, None, None, ["chivda"]),
    ("Sarson Tel", "सरसों तेल", "litre", 165, 18, 6, None, None, ["sarso tel", "sarson ka tel", "tel", "mustard oil", "oil", "तेल", "सरसों का तेल"]),
    ("Ghee", "घी", "litre", 600, 4, 2, None, None, ["desi ghee", "घी"]),
    ("Namak", "नमक", "packet", 25, 20, 6, 1, "kg", ["salt", "tata namak", "नमक"]),
    ("Doodh", "दूध", "packet", 30, 14, 10, 0.5, "litre", ["dudh", "milk", "amul", "amul doodh", "दूध"]),
    ("Bread", "ब्रेड", "packet", 45, 6, 4, None, None, ["double roti", "bred", "ब्रेड", "डबल रोटी"]),
    ("Ande", "अंडे", "piece", 7, 60, 24, None, None, ["anda", "egg", "eggs", "अंडा", "अंडे"]),
    ("Maggi", "मैगी", "packet", 14, 40, 12, None, None, ["maggie", "noodles", "मैगी", "मैग्गी"]),
    ("Parle-G", "पारले जी", "packet", 10, 48, 12, None, None, ["parle g", "parle ji", "parleg", "parle", "biscuit", "पारले जी", "बिस्कुट"]),
    ("Surf", "सर्फ", "packet", 65, 15, 5, 0.5, "kg", ["surf excel", "sarf", "detergent", "washing powder", "सर्फ", "सर्फ एक्सेल"]),
    ("Sabun", "साबुन", "piece", 35, 24, 6, None, None, ["soap", "lux", "lux sabun", "nahane ka sabun", "साबुन", "लक्स", "लक्स साबुन"]),
    ("Chai Patti", "चाय पत्ती", "packet", 130, 10, 4, 0.25, "kg", ["chai", "chaipatti", "tea", "tea patti", "चाय", "चायपत्ती"]),
    ("Haldi", "हल्दी", "packet", 30, 3, 4, None, None, ["turmeric", "हल्दी"]),
    ("Lal Mirch", "लाल मिर्च", "packet", 35, 9, 4, None, None, ["mirch", "mirchi", "chilli", "मिर्च", "मिर्ची"]),
    ("Maachis", "माचिस", "piece", 2, 50, 10, None, None, ["machis", "matchbox", "माचिस"]),
    ("Colgate", "कोलगेट", "piece", 55, 8, 3, None, None, ["toothpaste", "manjan", "paste", "कोलगेट", "मंजन"]),
    ("Gehu", "गेहूँ", "kg", 40, 20, 5, None, None, ["gehun", "wheat", "whole wheat", "गेहूं"]),
]

# name, name_hi, phone (None for demo customers, so reminders open WhatsApp
# without a number and nobody real is messaged)
CUSTOMERS = [
    ("Ramesh Kumar", "रमेश कुमार", None),
    ("Sunil Sharma", "सुनील शर्मा", None),
    ("Sunil Verma", "सुनील वर्मा", None),
    ("Sita Devi", "सीता देवी", None),
    ("Lakshmi Rao", "लक्ष्मी राव", None),
    ("Mohan Lal", "मोहन लाल", None),
    ("Imran Ali", "इमरान अली", None),
    ("Pooja Singh", "पूजा सिंह", None),
]

# Past khata activity: (customer index, days ago, hour, kind, items or amount)
# kind "bill" = goods taken on udhaar, "pay" = money paid back.
HISTORY = [
    (5, 20, 18, "bill", [("Aata", 5), ("Sarson Tel", 2), ("Cheeni", 2)]),     # Mohan: 225+330+88 = 643
    (1, 12, 19, "bill", [("Chawal", 5), ("Toor Dal", 2), ("Ghee", 0.5)]),     # Sunil S: 300+280+300 = 880
    (1, 9, 11, "pay", 80),                                                      # Sunil S: 800
    (6, 8, 10, "bill", [("Maggi", 6), ("Bread", 2)]),                          # Imran: 84+90 = 174
    (6, 6, 17, "pay", 174),                                                     # Imran: 0
    (3, 5, 9, "bill", [("Doodh", 2), ("Bread", 1), ("Ande", 3)]),             # Sita: 60+45+21 = 126
    (3, 4, 20, "pay", 6),                                                       # Sita: 120
    (0, 3, 19, "bill", [("Aata", 5), ("Cheeni", 2), ("Chai Patti", 1), ("Surf", 1)]),  # Ramesh: 225+88+130+65 = 508
    (0, 2, 12, "pay", 58),                                                      # Ramesh: 450
    (4, 2, 18, "bill", [("Chawal", 3), ("Moong Dal", 0.5)]),                   # Lakshmi: 180+60 = 240
    (2, 1, 20, "bill", [("Parle-G", 5), ("Doodh", 2), ("Sabun", 1)]),         # Sunil V: 50+60+35 = 145
]

# Cash bills earlier today (hour, items), only those before "now" are added.
TODAY_CASH = [
    (8, [("Doodh", 4), ("Bread", 2)]),
    (9, [("Aata", 10), ("Namak", 1)]),
    (10, [("Maggi", 4), ("Parle-G", 3), ("Maachis", 2)]),
    (11, [("Sarson Tel", 1), ("Haldi", 1), ("Lal Mirch", 1)]),
    (12, [("Chawal", 2), ("Toor Dal", 1)]),
]
