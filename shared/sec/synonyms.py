"""Synonym lists per figure (roadmap section 3, "SEC data — synonym method").

For each year separately, code tries a figure's list in order and takes the first name found, so a company that renames a
tag is caught on its own (Coca-Cola: 2023 `LongTermDebt`, 2024 `LongTermDebtAndCapitalLeaseObligations`). A new name is
added here when the `missing_data` ledger shows one. Each taxonomy has its own lists (`us-gaap` for 10-K / 10-Q, `ifrs-full`
for many 20-F filers).
"""

# figure → names tried in order. `duration` figures cover a period; the others are balance-sheet points (instant).
SYNONYMS: dict[str, dict[str, list[str]]] = {
    "us-gaap": {
        "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                    "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet"],
        "cost": ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"],
        "gross": ["GrossProfit"],
        "operating": ["OperatingIncomeLoss"],
        "pretax": ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                   "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"],
        "tax": ["IncomeTaxExpenseBenefit"],
        "net": ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"],
        "interest": ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt", "InterestAndDebtExpense"],
        "net_interest_income": ["InterestIncomeExpenseNonoperatingNet", "InterestIncomeExpenseNet"],
        "interest_income": ["InvestmentIncomeInterest", "InterestIncomeOther", "InvestmentIncomeInterestAndDividend"],
        "op_cash": ["NetCashProvidedByUsedInOperatingActivities"],
        "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
        "stock_comp": ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"],
        "dividends": ["PaymentsOfDividends", "PaymentsOfDividendsCommonStock", "PaymentsOfOrdinaryDividends"],
        "eps": ["EarningsPerShareDiluted"],
        "shares": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
        "gain_on_sale": ["GainLossOnSaleOfBusiness", "DisposalGroupNotDiscontinuedOperationGainLossOnDisposal",
                         "GainLossOnDispositionOfAssets"],
        "acquisitions": ["PaymentsToAcquireBusinessesNetOfCashAcquired"],
        # instant (balance sheet)
        # `Cash` last: Schlumberger (SLB) names its balance-sheet line only "Cash" (2021 on; its short-term investments are a line of their own).
        # Tried only when the two names before it are missing, so no company that already has them changes.
        "cash": ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "Cash"],
        "short_term_investments": ["ShortTermInvestments", "OtherShortTermInvestments"],
        # `MarketableSecurities` only counts when no `MarketableSecuritiesNoncurrent` is reported that year (then it is the
        # current line; Coca-Cola renamed its line in 2021). `DebtSecuritiesCurrent`: Nvidia from its July 2026 10-Q
        "marketable_securities": ["MarketableSecuritiesCurrent", "MarketableSecurities", "DebtSecuritiesCurrent"],
        "short_term_investments_partial": ["AvailableForSaleSecuritiesDebtSecuritiesCurrent",
                                           "DebtSecuritiesAvailableForSaleExcludingAccruedInterestCurrent"],
        "assets": ["Assets"],
        "current_liabilities": ["LiabilitiesCurrent"],
        "liabilities": ["Liabilities"],
        "leases": ["OperatingLeaseLiability"],
        # A1 (roadmap 10.6): capital return without goodwill and other intangibles. The total intangibles line first; when a
        # company reports only its parts, the indefinite-lived and the finite-lived parts are added (measures.tangible_return)
        "goodwill": ["Goodwill"],
        "intangibles": ["IntangibleAssetsNetExcludingGoodwill"],
        "intangibles_indefinite": ["IndefiniteLivedIntangibleAssetsExcludingGoodwill", "IndefiniteLivedTrademarks"],
        "intangibles_finite": ["FiniteLivedIntangibleAssetsNet"],
    },
    "ifrs-full": {
        # Names added 2026-11-19 (my approval, "1A"): each is last in its list, so a company that has an earlier name keeps it.
        # Tried on 60 companies first: only empty years fill, no figure changes. Left out on purpose: BHP's bank-loan interest
        # line (Unilever's interest would be ~10× too small), `FinanceCosts` (Eni's holds exchange losses), Shell's
        # "other long-term assets" capex line (Canadian Natural 2020 = 0).
        # `RevenueFromContractsWithCustomers`: TotalEnergies ("Sales", excise taxes included), ArcelorMittal, Teck, Suncor
        "revenue": ["Revenue", "RevenueFromContractsWithCustomers"],
        "cost": ["CostOfSales"],
        "gross": ["GrossProfit"],
        "operating": ["ProfitLossFromOperatingActivities"],
        "pretax": ["ProfitLossBeforeTax"],
        "tax": ["IncomeTaxExpenseContinuingOperations"],
        "net": ["ProfitLossAttributableToOwnersOfParent", "ProfitLoss"],
        "interest": ["InterestExpense", "InterestExpenseOnBorrowings"],
        "net_interest_income": [],
        "interest_income": ["InterestRevenueCalculatedUsingEffectiveInterestMethod", "FinanceIncome"],
        "op_cash": ["CashFlowsFromUsedInOperatingActivities"],
        # Rio Tinto, BP, ArcelorMittal: property, plant and equipment and intangibles bought, in one line
        "capex": ["PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
                  "PurchaseOfPropertyPlantAndEquipmentIntangibleAssetsOtherThanGoodwillInvestmentPropertyAndOtherNoncurrentAssets"],
        "stock_comp": ["AdjustmentsForSharebasedPayments", "ExpenseFromSharebasedPaymentTransactionsWithEmployees",
                       # Rio Tinto
                       "ExpenseFromSharebasedPaymentTransactionsInWhichGoodsOrServicesReceivedDidNotQualifyForRecognitionAsAssets"],
        "dividends": ["DividendsPaidClassifiedAsFinancingActivities", "DividendsPaid"],
        "eps": ["DilutedEarningsLossPerShare"],
        "shares": ["AdjustedWeightedAverageShares", "WeightedAverageShares"],
        "gain_on_sale": [],
        "acquisitions": [],
        "cash": ["CashAndCashEquivalents"],
        "short_term_investments": ["CurrentInvestments"],
        "marketable_securities": ["CurrentFinancialAssetsAtFairValueThroughProfitOrLoss"],
        "short_term_investments_partial": [],
        "assets": ["Assets"],
        # Rio Tinto 2020–2022, Sanofi: current liabilities without those of assets held for sale
        "current_liabilities": ["CurrentLiabilities",
                                "CurrentLiabilitiesOtherThanLiabilitiesIncludedInDisposalGroupsClassifiedAsHeldForSale"],
        "liabilities": ["Liabilities"],
        "leases": ["LeaseLiabilities"],
        "goodwill": ["Goodwill"],
        "intangibles": ["IntangibleAssetsOtherThanGoodwill"],
        "intangibles_indefinite": [],
        "intangibles_finite": [],
    },
}

INSTANT = {"cash", "short_term_investments", "marketable_securities", "short_term_investments_partial", "assets",
           "current_liabilities", "liabilities", "leases", "goodwill", "intangibles", "intangibles_indefinite", "intangibles_finite"}

# figures whose unit is not the reporting currency
UNIT_KIND = {"shares": "shares", "eps": "per_share"}

# Debt candidates, tried in order: (names, short-term already included?, all parts required?).
# The first complete group gives the total; the others are a check (roadmap: "a group counts only if all of its parts are
# found"; the convertible group: any part). `LongTermDebtNoncurrent` + current portion is tried before `LongTermDebt`
# (Pfizer 2020: `LongTermDebt` held a single 4 bn item).
DEBT_GROUPS: dict[str, list[tuple[list[str], bool, bool]]] = {
    "us-gaap": [
        (["LongTermDebtNoncurrent", "LongTermDebtCurrent"], False, True),
        (["LongTermDebtNoncurrent", "DebtCurrent"], True, True),
        (["LongTermDebt"], False, True),
        (["LongTermDebtAndCapitalLeaseObligations", "LongTermDebtAndCapitalLeaseObligationsCurrent"], False, True),
        (["ConvertibleDebtNoncurrent", "ConvertibleDebtCurrent", "ConvertibleNotesPayable", "LongTermNotesPayable"], False,
         False),
        # GE's 10-Qs (2026): the long-term part under the lease-inclusive name, the short-term part as `DebtCurrent`
        # (17.157 + 2.000 = 19.157 bn, the filing's total borrowings). Last, so it never replaces a group above; where one
        # of them is also complete it agrees within 1% (Boeing every year, GE 2023–2024).
        (["LongTermDebtAndCapitalLeaseObligations", "DebtCurrent"], True, True),
    ],
    "ifrs-full": [
        (["Borrowings"], True, True),
        (["LongtermBorrowings", "CurrentPortionOfLongtermBorrowings", "ShorttermBorrowings"], True, False),
        (["NoncurrentPortionOfNoncurrentBorrowings", "CurrentPortionOfNoncurrentBorrowings", "CurrentBorrowings"], True,
         False),
    ],
}

# Tried only when no group above is complete — never a candidate next to one (it is a part of the first group; Nike 2026 got a
# false "candidates disagree" when it was): Rivian and McDonald's (2026) report only the long-term line, no current portion
# (roadmap rule 45). Short-term borrowings are still added.
DEBT_LAST_RESORT: dict[str, list[tuple[list[str], bool, bool]]] = {
    "us-gaap": [(["LongTermDebtNoncurrent"], False, True)],
    "ifrs-full": [],
}

# Added only when the group does not already include short-term debt; only the first one found
# (`ShortTermBorrowings` often includes `CommercialPaper`).
SHORT_TERM_DEBT: dict[str, list[str]] = {"us-gaap": ["ShortTermBorrowings", "CommercialPaper"], "ifrs-full": []}

# The balance sheet's own total of current debt (current maturities + short-term borrowings + commercial paper). When a group
# made of a long-term part and a current part is used, the current side we add up (its current part + the short-term addition)
# is checked against it: off by more than 1% either way, the balance sheet's total is used instead (the auditor's disputes of
# 2026-12-13: IBM's current maturities counted twice; KO's short-term loans missing). Pairs: (long-term part, current part).
DEBT_CURRENT_TOTAL: dict[str, str | None] = {"us-gaap": "DebtCurrent", "ifrs-full": None}
DEBT_PAIRS: dict[str, list[tuple[str, str]]] = {
    "us-gaap": [("LongTermDebtNoncurrent", "LongTermDebtCurrent"),
                ("LongTermDebtAndCapitalLeaseObligations", "LongTermDebtAndCapitalLeaseObligationsCurrent")],
    "ifrs-full": [],
}


# Debt-balance names that stop the "no debt" assumption when they hold a value other than zero (roadmap section 3, "A company
# with no debt"). The group names and `SHORT_TERM_DEBT` count too.
DEBT_BALANCE_EXTRA: dict[str, list[str]] = {
    "us-gaap": ["DebtInstrumentCarryingAmount", "NotesPayable", "SeniorNotes", "SecuredDebt", "UnsecuredDebt", "LineOfCredit",
                "LongTermLineOfCredit"],
    "ifrs-full": [],
}


def debt_balance_names(taxonomy: str) -> set[str]:
    return ({n for group, _, _ in DEBT_GROUPS[taxonomy] for n in group} | set(SHORT_TERM_DEBT[taxonomy])
            | set(DEBT_BALANCE_EXTRA[taxonomy]))


# names read only to check another name (kept in the sample data)
CHECK_NAMES = {"us-gaap": {"MarketableSecuritiesNoncurrent"}, "ifrs-full": set()}


def all_names(taxonomy: str) -> set[str]:
    names = {n for names in SYNONYMS[taxonomy].values() for n in names} | CHECK_NAMES[taxonomy]
    names |= {n for group, _, _ in DEBT_GROUPS[taxonomy] + DEBT_LAST_RESORT[taxonomy] for n in group}
    names |= set(SHORT_TERM_DEBT[taxonomy]) | set(DEBT_BALANCE_EXTRA[taxonomy])
    names |= {DEBT_CURRENT_TOTAL[taxonomy]} - {None}
    return names
