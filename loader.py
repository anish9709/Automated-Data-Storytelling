"""Turns the 7-sheet AdventureWorks workbook (a star schema) into one flat table, like Power BI's model does."""
import io

import pandas as pd

REQUIRED = ["fact_sales", "sales order", "dim_date", "dim_product", "dim_customer", "dim_reseller", "dim_sales territory"]


def _norm(name):
    name = name.strip().lower()
    return name[:-5] if name.endswith("_data") else name


def build_model(sheets):
    """sheets: {sheet name: DataFrame}. Returns (flat table, meta)."""
    t = {_norm(k): v for k, v in sheets.items()}
    missing = [r for r in REQUIRED if r not in t]
    if missing:
        raise ValueError(f"Sheets missing from the workbook: {missing}. Found: {list(sheets)}")
    fact, order, date = t["fact_sales"].copy(), t["sales order"], t["dim_date"].copy()
    product, customer, reseller, terr = t["dim_product"], t["dim_customer"], t["dim_reseller"], t["dim_sales territory"]
    for d in (fact, order, date, product, customer, reseller, terr):
        d.columns = d.columns.str.strip()

    date["Date"] = pd.to_datetime(date["Date"])
    date["_Month"] = (date["MonthKey"] // 100).astype(str) + "-" + (date["MonthKey"] % 100).astype(str).str.zfill(2)
    n = len(fact)
    flat = (fact
            .merge(order[["SalesOrderLineKey", "Channel", "Sales Order"]], on="SalesOrderLineKey", how="left")
            .merge(date[["DateKey", "Date", "Fiscal Year", "Fiscal Quarter", "_Month"]],
                   left_on="OrderDateKey", right_on="DateKey", how="left")
            .merge(product[["ProductKey", "Product", "Category", "Subcategory", "Color"]], on="ProductKey", how="left")
            .merge(customer[["CustomerKey", "Customer", "Country-Region"]].rename(
                columns={"Country-Region": "Customer Country-Region"}), on="CustomerKey", how="left")
            .merge(reseller[["ResellerKey", "Reseller", "Business Type", "Country-Region"]].rename(
                columns={"Country-Region": "Reseller Country-Region"}), on="ResellerKey", how="left")
            .merge(terr[["SalesTerritoryKey", "Region", "Group"]].rename(
                columns={"Region": "Sales Territory Region", "Group": "Sales Territory Group"}),
                on="SalesTerritoryKey", how="left"))
    assert len(flat) == n, "A table join changed the row count (duplicate keys in a dimension sheet)"
    flat["Profit"] = flat["Sales Amount"] - flat["Total Product Cost"]

    issues = []
    for col, label in [("Channel", "sales channel"), ("Date", "order date"), ("Product", "product"),
                       ("Customer", "customer"), ("Reseller", "reseller")]:
        k = int(flat[col].isna().sum())
        if k:
            issues.append(f"{k:,} sales rows have no matching {label} in the lookup sheets.")
    dup = int(flat["SalesOrderLineKey"].duplicated().sum())
    if dup:
        issues.append(f"{dup:,} duplicate order lines (SalesOrderLineKey).")
    neg = int((flat["Sales Amount"] < 0).sum())
    if neg:
        issues.append(f"{neg:,} rows have a negative Sales Amount (returns or errors).")

    meta = {"calendar": date[["Date", "Fiscal Year", "Fiscal Quarter", "_Month"]],
            "model_issues": issues, "customer_rows": len(customer), "product_rows": len(product)}
    return flat, meta


def load_workbook(source):
    """source: a file path or the bytes of an uploaded .xlsx"""
    if isinstance(source, (bytes, bytearray)):
        source = io.BytesIO(source)
    return build_model(pd.read_excel(source, sheet_name=None))
