"""The controlled list of measures. `category` says what a record is about, `metric` exactly what is measured.

Two answers keep a model from choosing the nearest wrong name: `other` (something is measured, but this list has no name for it;
`what` then says it in words) and null (nothing is measured, for example a strike). Where a post does not say which kind it
means ("exports rose 5%", "profit rose"), there is a general name: `exports`, `imports`, `sales`, `profit`, `price`."""

from __future__ import annotations

import re
from typing import NamedTuple

from shared.radar import aliases

OTHER = "other"


class Metric(NamedTuple):
    categories: tuple            # the categories it can stand under
    meaning: str                 # one line, sent to the model
    words: str = ""              # how posts call it (a pattern, Turkish and English); only for names that get mixed up
    group: str = ""              # names that get mixed up with one another


_PROFIT = r"k[âa]r(?:ı|ın|ını|ına|ında|lar|ları|lılık|lılığı)?\b"
METRICS = {
    # price
    "price": Metric(("price",), "a price; the post does not say whose, or it is a market or exchange price"),
    "selling_price": Metric(("price",), "the price a producer or seller asks", r"satış fiyat|selling price|offer price", "side"),
    "purchase_price": Metric(("price", "cost"), "the price a buyer pays", r"al[ıi]m fiyat|alış fiyat|purchase price|buying price", "side"),
    "price_premium": Metric(("price",), "what is paid above a benchmark price, not the price itself", r"prim|premium", "side"),
    "processing_fee": Metric(("price", "cost"), "treatment, refining or smelting charge"),
    "freight_rate": Metric(("price", "cost"), "the price of transport"),
    # inventory
    "stock_level": Metric(("inventory",), "how much is in stock"),
    "stock_draw": Metric(("inventory",), "how much left the stocks"),
    "stock_build": Metric(("inventory",), "how much was added to the stocks"),
    # production and capacity
    "production_volume": Metric(("production",), "how much is produced"),
    "production_loss": Metric(("production", "incident", "labour"), "how much is not produced because of a stop or a cut"),
    "capacity": Metric(("capacity", "production"), "how much could be produced, not how much is"),
    "capacity_utilisation": Metric(("production", "capacity"), "the share of capacity in use"),
    "reserves": Metric(("capacity", "production"), "what is in the ground"),
    # trade
    "exports": Metric(("trade",), "exports; the post does not say volume or revenue"),
    "export_volume": Metric(("trade",), "the quantity exported", r"ihracat (?:miktar|hacm)|export volume", "exports"),
    "export_revenue": Metric(("trade",), "the money from exports", r"ihracat (?:gelir|değer|tutar)|export (?:revenue|value|earning)", "exports"),
    "imports": Metric(("trade",), "imports; the post does not say volume or value"),
    "import_volume": Metric(("trade",), "the quantity imported", r"ithalat (?:miktar|hacm)|import volume", "imports"),
    "import_value": Metric(("trade",), "the money paid for imports", r"ithalat (?:gider|değer|tutar|fatura)|import (?:value|bill|cost)", "imports"),
    "shipment_volume": Metric(("trade",), "the quantity shipped, loaded or arrived; the post does not call it an export or an import"),
    "trade_balance": Metric(("trade", "macro"), "exports minus imports"),
    # demand
    "consumption": Metric(("demand",), "how much is used"),
    "sales": Metric(("demand", "results"), "sales; the post does not say volume or revenue"),
    "sales_volume": Metric(("demand", "results"), "the quantity sold"),
    "new_orders": Metric(("demand", "results"), "orders received"),
    "order_backlog": Metric(("demand", "results"), "orders not yet delivered"),
    # cost, policy, labour
    "input_cost": Metric(("cost",), "what raw materials, energy or parts cost the producer"),
    "unit_cost": Metric(("cost", "results"), "the cost of one unit produced"),
    "tax_rate": Metric(("policy",), "a tax, royalty or export duty"),
    "tariff_rate": Metric(("policy", "trade"), "a duty on imports"),
    "quota": Metric(("policy", "trade"), "a quantity a rule allows"),
    "wage": Metric(("labour", "cost"), "pay"),
    "headcount": Metric(("labour",), "number of employees"),
    # results
    "revenue": Metric(("results",), "sales in money", r"gelir|ciro|hasılat|revenue|turnover|net sales|satışlar", "results"),
    "gross_profit": Metric(("results",), "gross profit", r"brüt k[âa]r|gross profit", "results"),
    "operating_profit": Metric(("results",), "operating profit", r"faaliyet k[âa]r|esas faaliyet|operating (?:profit|income)|\bebit\b", "results"),
    "ebitda": Metric(("results",), "EBITDA", r"\bebitda\b|favök", "results"),
    "net_income": Metric(("results",), "net profit or loss", r"net (?:dönem )?k[âa]r|net zarar|net (?:income|profit|loss)", "results"),
    "margin": Metric(("results",), "any profit margin; `what` says which", r"marj|margin", "results"),
    "profit": Metric(("results",), "profit or loss; the post does not say which kind", _PROFIT + r"|profit|earnings|zarar|\bloss", "results"),
    "earnings_per_share": Metric(("results",), "profit per share"),
    "cash_flow": Metric(("results",), "cash flow"),
    "capex": Metric(("results", "capacity", "deal"), "money for plants and equipment"),
    "debt": Metric(("results", "deal"), "debt"),
    "dividend": Metric(("results",), "dividend"),
    # deals
    "deal_value": Metric(("deal",), "the money of a purchase, sale or contract"),
    "stake": Metric(("deal",), "a share of a company"),
    # macro
    "interest_rate": Metric(("macro", "policy"), "an interest rate or bond yield"),
    "inflation": Metric(("macro",), "inflation"),
    "exchange_rate": Metric(("macro",), "one currency in another"),
    "economic_growth": Metric(("macro",), "growth of an economy"),
    "unemployment": Metric(("macro", "labour"), "unemployment"),
    "activity_index": Metric(("macro",), "a survey index such as PMI"),
    # views
    "target_price": Metric(("analyst_view",), "the share price an institution sets as its target"),
    "rating": Metric(("analyst_view",), "an institution's rating; `what` gives its words"),
}
NAMES = (*METRICS, OTHER)


def listing() -> str:
    """The dictionary as the model sees it."""
    return "\n".join(f"- {name} ({'/'.join(m.categories)}): {m.meaning}" for name, m in METRICS.items())


def fits(metric: str | None, category: str) -> bool:
    return metric in (None, OTHER) or category == "other" or category in METRICS[metric].categories


def _says(pattern: str, text: str) -> bool:
    """Both lower cases are tried: the Turkish one turns the I of "Import" into ı."""
    return bool(re.search(rf"(?<!\w)(?:{pattern})", aliases.lower_tr(text)) or re.search(rf"(?<!\w)(?:{pattern})", text.lower()))


def contradicted(metric: str | None, text: str) -> str | None:
    """The other measure these words name, when they do not name `metric` itself: profit stored as revenue, a purchase price as a
    selling price. Words that name neither say nothing."""
    mine = METRICS.get(metric)
    if mine is None or not mine.words or _says(mine.words, text):
        return None
    return next((name for name, m in METRICS.items() if name != metric and m.group == mine.group and _says(m.words, text)), None)
