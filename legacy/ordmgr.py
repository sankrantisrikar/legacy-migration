# ORDMGR.PY -- order management batch routines
# Brindlewick Supply Co. (internal use only)
#
# rev 1.0  initial version
# rev 1.4  volume discounts
# rev 2.1  promo codes (marketing req)
# rev 2.3  loyalty tiers
# rev 2.7  island region fix, see ticket 4471
# rev 3.0  express shipping
# rev 3.2  DO NOT TOUCH ship_cost WITHOUT ASKING WAREHOUSE
#
# NOTE: call init_all() before first order of the day.

import sys
import time

DEBUG = 0
VERSION = "3.2"

# ---- tables ---------------------------------------------------------
TAX_TBL = {"NR": 0.07, "SR": 0.0825, "EA": 0.06, "WE": 0.095, "IS": 0.0}
PROMOS = {"SAVE10": 0.10, "WELCOME5": 0.05, "BULK7": 0.075}
OLD_PROMOS = {"SPRING": 0.2}        # not used any more
START_STOCK = {"A100": 4000, "A200": 2500, "B300": 1800, "B310": 900,
               "C400": 9000, "C410": 350, "D500": 150, "E600": 20000}
TRANS = {"NEW": ["PRICED", "REJECTED"],
         "PRICED": ["RESERVED", "BACKORDER", "CANCELLED"],
         "RESERVED": ["PAID", "CANCELLED"],
         "BACKORDER": ["RESERVED", "CANCELLED"],
         "PAID": ["SHIPPED", "CANCELLED"],
         "SHIPPED": ["RETURNED"]}

# ---- global state ---------------------------------------------------
INVENTORY = {}
ORDERS = {}          # order id -> status
RESERVED = {}        # order id -> list of (sku, qty)
g_gross = 0.0        # gross of the order priced last
g_sub = 0.0
g_lines = []
LAST_ERR = ""
ord_cnt = 0
_tmp = None


def init_all():
    global INVENTORY, ORDERS, RESERVED, g_gross, g_sub, g_lines, LAST_ERR, ord_cnt
    INVENTORY = {}
    for k in START_STOCK.keys():
        INVENTORY[k] = START_STOCK[k]
    ORDERS = {}
    RESERVED = {}
    g_gross = 0.0
    g_sub = 0.0
    g_lines = []
    LAST_ERR = ""
    ord_cnt = 0


def dbg(msg):
    if DEBUG == 1:
        sys.stderr.write("%s ORDMGR: %s\n" % (time.strftime("%H:%M:%S"), msg))


def rnd2(x):
    # round to cents
    return int(x * 100 + 0.5) / 100.0


def trunc2(x):
    return int(x * 100) / 100.0


# ---- PRICING --------------------------------------------------------
def PriceLine(sku, qty, price, promo):
    # returns gross, discount amount, kind
    gross = qty * price
    d = 0.0
    kind = "NONE"
    if qty > 10:
        d = 0.05
        kind = "VOL"
    if qty > 50:
        d = 0.10
    if qty >= 100:
        d = 0.15
    if promo in PROMOS:
        d = PROMOS[promo]
        kind = "PROMO"
    disc = rnd2(gross * d)
    return gross, disc, kind


def calc_discount_OLD(qty, price):
    # old scheme before rev 1.4, kept for the year end report
    if qty > 25:
        return qty * price * 0.04
    return 0


def calc_order_price(o):
    global g_gross, g_sub, g_lines
    g_lines = []
    tot_gross = 0.0
    tot_disc = 0.0
    sub = 0.0
    promo = o.get("promo")
    if promo is None:
        promo = ""
    promo = promo.strip()
    for l in o["lines"]:
        gross, disc, kind = PriceLine(l["sku"], l["qty"], l["price"], promo)
        net = rnd2(gross - disc)
        tot_gross = tot_gross + gross
        tot_disc = tot_disc + disc
        sub = sub + net
        g_lines.append({"sku": l["sku"], "net": net, "kind": kind})
    sub = rnd2(sub)
    # loyalty
    loy = 0.0
    ctype = o.get("cust_type", "STD")
    if ctype == "GOLD":
        loy = trunc2(sub * 0.03)
    elif ctype == "SILVER":
        loy = trunc2(sub * 0.01)
    elif ctype == "STAFF":
        if 0:
            loy = sub * 0.5      # staff sale ended
    sub = rnd2(sub - loy)
    # small order handling
    fee = 0.0
    if sub < 25.0:
        if o["region"] != "IS":
            fee = 3.5
    sub = rnd2(sub + fee)
    g_gross = rnd2(tot_gross)
    g_sub = sub
    dbg("priced %s gross=%.2f sub=%.2f" % (o.get("id"), g_gross, g_sub))
    return {"gross": g_gross, "discount": rnd2(tot_disc), "loyalty": loy,
            "small_order_fee": fee, "subtotal": sub, "lines": g_lines}


# ---- SHIPPING -------------------------------------------------------
def ship_cost(o):
    # must be called AFTER calc_order_price
    w = 0.0
    for l in o["lines"]:
        w = w + l["qty"] * l["weight"]
    meth = o.get("ship", "STD")
    reg = o["region"]
    if meth == "PKP":
        return {"method": "PKP", "cost": 0.0, "kg": 0}
    if meth != "EXP":
        meth = "STD"
    if meth == "EXP" and reg == "NR":
        meth = "STD"            # no express up north
    kg = int(w) + 1
    if g_gross >= 150.0 and reg != "IS" and meth == "STD":
        return {"method": meth, "cost": 0.0, "kg": kg}
    if w > 30:
        c = 55.0
    else:
        c = 4.5 + 1.25 * kg
        if meth == "EXP":
            c = rnd2(c * 1.8)
    if reg == "IS":
        c = c + 12.0
    return {"method": meth, "cost": rnd2(c), "kg": kg}


def ShipCostZone(zone, kg):
    # zone pricing, never rolled out
    if zone == 1:
        return 3.0 + kg
    if zone == 2:
        return 5.0 + kg * 1.5
    return 9.99


# ---- TAX ------------------------------------------------------------
def calc_tax(o, sub, ship):
    reg = o["region"]
    if reg in TAX_TBL:
        r = TAX_TBL[reg]
    else:
        r = 0.05
    base = sub
    if reg == "WE":
        base = sub + ship
    t = trunc2(base * r)
    if reg == "EA" and sub > 500:
        t = trunc2(500 * r + (sub - 500) * r / 2)
    return t


# ---- INVENTORY ------------------------------------------------------
def reserve_stock(o):
    # returns 1 if everything reserved, 0 if short
    oid = o["id"]
    RESERVED[oid] = []
    ok = 1
    for l in o["lines"]:
        have = INVENTORY.get(l["sku"], 0)
        if have >= l["qty"]:
            INVENTORY[l["sku"]] = have - l["qty"]
            RESERVED[oid].append((l["sku"], l["qty"]))
        else:
            ok = 0
    return ok


def release_stock(oid):
    lst = RESERVED.get(oid, [])
    for sku, q in lst:
        INVENTORY[sku] = INVENTORY[sku] + q
    RESERVED[oid] = []


# ---- STATUS ---------------------------------------------------------
def set_status(oid, new):
    global LAST_ERR
    cur = ORDERS.get(oid, "NEW")
    if new in TRANS.get(cur, []):
        ORDERS[oid] = new
        return 1
    LAST_ERR = "bad transition %s -> %s for %s" % (cur, new, oid)
    return 0


def do_event(oid, ev):
    cur = ORDERS.get(oid, "NEW")
    if ev == "PAY":
        return set_status(oid, "PAID")
    if ev == "SHIP":
        return set_status(oid, "SHIPPED")
    if ev == "RETURN":
        return set_status(oid, "RETURNED")
    if ev == "CANCEL":
        r = set_status(oid, "CANCELLED")
        if r == 1 and cur != "PAID":
            release_stock(oid)
        return r
    return 0


# ---- REPORTS --------------------------------------------------------
def restock(sku, qty):
    # called by the warehouse import job
    if sku not in INVENTORY:
        INVENTORY[sku] = 0
    INVENTORY[sku] = INVENTORY[sku] + qty
    return INVENTORY[sku]


def day_end_report():
    # counts per status, printed by the night job
    cnt = {}
    for oid in ORDERS.keys():
        st = ORDERS[oid]
        if st not in cnt:
            cnt[st] = 0
        cnt[st] = cnt[st] + 1
    low = []
    for sku in INVENTORY.keys():
        if INVENTORY[sku] < 20:
            low.append(sku)
    low.sort()
    return {"orders": ord_cnt, "by_status": cnt, "low_stock": low}


# ---- MAIN ENTRY -----------------------------------------------------
def process_order(o):
    global ord_cnt, LAST_ERR
    ord_cnt = ord_cnt + 1
    LAST_ERR = ""
    oid = o["id"]
    ORDERS[oid] = "NEW"
    res = {"id": oid, "status": "NEW", "pricing": None, "shipping": None,
           "tax": 0.0, "total": 0.0, "reserved": [], "ignored_events": 0}
    bad = 0
    if len(o["lines"]) == 0:
        bad = 1
    for l in o["lines"]:
        if l["qty"] <= 0:
            bad = 1
    if bad:
        set_status(oid, "REJECTED")
        res["status"] = "REJECTED"
        return res
    p = calc_order_price(o)
    set_status(oid, "PRICED")
    s = ship_cost(o)
    t = calc_tax(o, p["subtotal"], s["cost"])
    if reserve_stock(o) == 1:
        set_status(oid, "RESERVED")
    else:
        set_status(oid, "BACKORDER")
    n = 0
    for ev in o.get("events", []):
        if do_event(oid, ev) == 0:
            n = n + 1
    res["pricing"] = p
    res["shipping"] = s
    res["tax"] = t
    res["total"] = rnd2(p["subtotal"] + s["cost"] + t)
    res["status"] = ORDERS[oid]
    res["reserved"] = [list(x) for x in RESERVED[oid]]
    res["ignored_events"] = n
    return res


if __name__ == "__main__":
    init_all()
    demo = {"id": "T1", "region": "NR", "cust_type": "GOLD", "promo": "",
            "ship": "STD", "lines": [{"sku": "A100", "qty": 11, "price": 9.99,
                                      "weight": 0.4}]}
    print(process_order(demo))
