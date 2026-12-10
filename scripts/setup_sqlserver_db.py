"""Create and seed the AgenticAnalyticsDB database in local SQL Server (SQLEXPRESS)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pyodbc

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from shared.config import load_project_env


def _conn_str(database: str) -> str:
    load_project_env()
    driver = os.getenv("SQLSERVER_DRIVER", "ODBC Driver 18 for SQL Server").strip()
    server = os.getenv("SQLSERVER_SERVER", r".\SQLEXPRESS").strip()
    trusted = os.getenv("SQLSERVER_TRUSTED_CONNECTION", "yes").strip().lower()
    if trusted in {"yes", "true", "1"}:
        return (
            f"DRIVER={{{driver}}};"
            f"SERVER={server};"
            f"DATABASE={database};"
            "Trusted_Connection=yes;"
            "TrustServerCertificate=yes;"
        )
    user = os.getenv("SQLSERVER_USER", "").strip()
    password = os.getenv("SQLSERVER_PASSWORD", "").strip()
    return (
        f"DRIVER={{{driver}}};"
        f"SERVER={server};"
        f"DATABASE={database};"
        f"UID={user};PWD={password};"
        "TrustServerCertificate=yes;"
    )


def setup_database(db_name: str | None = None, reset: bool = False) -> dict[str, int]:
    load_project_env()
    target_db = db_name or os.getenv("SQLSERVER_DATABASE", "AgenticAnalyticsDB").strip()

    # 1. Create database if it does not exist
    master_conn = pyodbc.connect(_conn_str("master"), autocommit=True)
    try:
        cur = master_conn.cursor()
        cur.execute(
            "IF DB_ID(?) IS NULL EXEC('CREATE DATABASE [' + ? + ']')",
            (target_db, target_db),
        )
    finally:
        master_conn.close()

    # 2. Create tables + indexes + seed dummy data
    conn = pyodbc.connect(_conn_str(target_db))
    try:
        cur = conn.cursor()
        if reset:
            cur.execute(
                """
                IF OBJECT_ID('dbo.store_visits', 'U') IS NOT NULL DROP TABLE dbo.store_visits;
                IF OBJECT_ID('dbo.orders', 'U') IS NOT NULL DROP TABLE dbo.orders;
                IF OBJECT_ID('dbo.products', 'U') IS NOT NULL DROP TABLE dbo.products;
                IF OBJECT_ID('dbo.customers', 'U') IS NOT NULL DROP TABLE dbo.customers;
                """
            )

        cur.execute(
            """
            IF OBJECT_ID('dbo.customers', 'U') IS NULL
            CREATE TABLE dbo.customers (
                customer_id NVARCHAR(20) NOT NULL PRIMARY KEY,
                name NVARCHAR(120) NOT NULL,
                email NVARCHAR(160) NOT NULL,
                city NVARCHAR(80) NOT NULL,
                segment NVARCHAR(40) NOT NULL,
                joined_at DATE NOT NULL
            );

            IF OBJECT_ID('dbo.products', 'U') IS NULL
            CREATE TABLE dbo.products (
                product_id NVARCHAR(20) NOT NULL PRIMARY KEY,
                name NVARCHAR(120) NOT NULL,
                category NVARCHAR(60) NOT NULL,
                unit_price FLOAT NOT NULL,
                stock_qty INT NOT NULL
            );

            IF OBJECT_ID('dbo.orders', 'U') IS NULL
            CREATE TABLE dbo.orders (
                order_id NVARCHAR(20) NOT NULL PRIMARY KEY,
                customer_id NVARCHAR(20) NOT NULL REFERENCES dbo.customers(customer_id),
                product_id NVARCHAR(20) NOT NULL REFERENCES dbo.products(product_id),
                quantity INT NOT NULL,
                total_amount FLOAT NOT NULL,
                channel NVARCHAR(40) NOT NULL,
                order_date DATE NOT NULL,
                status NVARCHAR(30) NOT NULL
            );

            IF OBJECT_ID('dbo.store_visits', 'U') IS NULL
            CREATE TABLE dbo.store_visits (
                visit_id NVARCHAR(20) NOT NULL PRIMARY KEY,
                customer_id NVARCHAR(20) NOT NULL REFERENCES dbo.customers(customer_id),
                city NVARCHAR(80) NOT NULL,
                visit_date DATE NOT NULL,
                converted BIT NOT NULL,
                spend_estimate FLOAT NOT NULL
            );
            """
        )

        # Helpful indexes for analytics queries
        cur.execute(
            """
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_orders_customer_id')
                CREATE INDEX IX_orders_customer_id ON dbo.orders(customer_id);
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_orders_product_id')
                CREATE INDEX IX_orders_product_id ON dbo.orders(product_id);
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_orders_status_date')
                CREATE INDEX IX_orders_status_date ON dbo.orders(status, order_date);
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_store_visits_city')
                CREATE INDEX IX_store_visits_city ON dbo.store_visits(city);
            """
        )

        # Seed only if customers table is empty
        existing = cur.execute("SELECT COUNT(*) FROM dbo.customers").fetchone()[0]
        if existing == 0:
            customers = [
                ("C001", "Aarav Sharma", "aarav@cloudscale.io", "Mumbai", "Enterprise", "2025-11-10"),
                ("C002", "Priya Nair", "priya@finpulse.in", "Bengaluru", "SMB", "2025-12-03"),
                ("C003", "Rohan Verma", "rohan@retailhub.in", "Delhi", "Retail", "2026-01-14"),
                ("C004", "Sneha Iyer", "sneha@nexatech.com", "Bengaluru", "Enterprise", "2026-01-22"),
                ("C005", "Vikram Malhotra", "vikram@urbancart.in", "Mumbai", "SMB", "2026-02-05"),
                ("C006", "Ananya Kulkarni", "ananya@craftworks.in", "Pune", "Retail", "2026-02-19"),
                ("C007", "Karan Mehta", "karan@brightmed.in", "Ahmedabad", "SMB", "2026-03-01"),
                ("C008", "Dhiraj Mishra", "dhiraj@agentbuilder.dev", "Faridabad", "Enterprise", "2026-03-11"),
                ("C009", "Meera Joshi", "meera@veloxdata.in", "Hyderabad", "Enterprise", "2026-03-18"),
                ("C010", "Arjun Kapoor", "arjun@quickmart.in", "Delhi", "Retail", "2026-04-02"),
                ("C011", "Neha Gupta", "neha@solarishealth.in", "Pune", "SMB", "2026-04-12"),
                ("C012", "Siddharth Rao", "sid@kinetix.ai", "Hyderabad", "Enterprise", "2026-04-20"),
            ]
            cur.executemany(
                "INSERT INTO dbo.customers (customer_id, name, email, city, segment, joined_at) VALUES (?, ?, ?, ?, ?, ?)",
                customers,
            )

            products = [
                ("P101", "Cloud Gateway Pro", "Hardware", 1200.0, 42),
                ("P102", "AI Support Suite", "Software", 850.0, 999),
                ("P103", "Smart POS Terminal", "Hardware", 640.0, 28),
                ("P104", "Analytics Add-on", "Software", 420.0, 999),
                ("P105", "Managed Onboarding", "Services", 300.0, 50),
                ("P106", "Edge Sensor Kit", "Hardware", 240.0, 75),
                ("P107", "Security Shield Pack", "Software", 550.0, 999),
                ("P108", "24x7 SLA Care", "Services", 450.0, 120),
            ]
            cur.executemany(
                "INSERT INTO dbo.products (product_id, name, category, unit_price, stock_qty) VALUES (?, ?, ?, ?, ?)",
                products,
            )

            orders = [
                ("ORD-1001", "C001", "P101", 2, 2400.0, "Online", "2026-01-15", "completed"),
                ("ORD-1002", "C001", "P102", 3, 2550.0, "Online", "2026-01-20", "completed"),
                ("ORD-1003", "C002", "P103", 1, 640.0, "Store", "2026-02-02", "completed"),
                ("ORD-1004", "C003", "P104", 2, 840.0, "Online", "2026-02-11", "completed"),
                ("ORD-1005", "C004", "P102", 4, 3400.0, "Online", "2026-02-18", "completed"),
                ("ORD-1006", "C005", "P105", 2, 600.0, "Store", "2026-02-24", "completed"),
                ("ORD-1007", "C002", "P104", 1, 420.0, "Online", "2026-03-04", "completed"),
                ("ORD-1008", "C006", "P106", 3, 720.0, "Store", "2026-03-09", "cancelled"),
                ("ORD-1009", "C007", "P103", 2, 1280.0, "Store", "2026-03-14", "completed"),
                ("ORD-1010", "C008", "P101", 3, 3600.0, "Store", "2026-03-19", "completed"),
                ("ORD-1011", "C008", "P102", 2, 1700.0, "Online", "2026-03-22", "completed"),
                ("ORD-1012", "C003", "P106", 2, 480.0, "Store", "2026-03-27", "completed"),
                ("ORD-1013", "C004", "P105", 3, 900.0, "Online", "2026-04-03", "completed"),
                ("ORD-1014", "C005", "P104", 3, 1260.0, "Online", "2026-04-06", "completed"),
                ("ORD-1015", "C009", "P107", 4, 2200.0, "Online", "2026-04-11", "completed"),
                ("ORD-1016", "C010", "P103", 1, 640.0, "Store", "2026-04-15", "completed"),
                ("ORD-1017", "C011", "P108", 2, 900.0, "Online", "2026-04-21", "completed"),
                ("ORD-1018", "C012", "P101", 2, 2400.0, "Online", "2026-05-03", "completed"),
                ("ORD-1019", "C009", "P102", 2, 1700.0, "Online", "2026-05-09", "completed"),
                ("ORD-1020", "C006", "P105", 1, 300.0, "Store", "2026-05-14", "completed"),
                ("ORD-1021", "C011", "P107", 2, 1100.0, "Online", "2026-05-19", "completed"),
                ("ORD-1022", "C012", "P108", 3, 1350.0, "Store", "2026-05-24", "completed"),
                ("ORD-1023", "C007", "P106", 2, 480.0, "Store", "2026-05-29", "pending"),
                ("ORD-1024", "C001", "P107", 2, 1100.0, "Online", "2026-06-04", "completed"),
                ("ORD-1025", "C010", "P104", 2, 840.0, "Online", "2026-06-09", "completed"),
            ]
            cur.executemany(
                "INSERT INTO dbo.orders (order_id, customer_id, product_id, quantity, total_amount, channel, order_date, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                orders,
            )

            visits = [
                ("V001", "C001", "Mumbai", "2026-01-12", 1, 2400.0),
                ("V002", "C002", "Bengaluru", "2026-02-01", 1, 640.0),
                ("V003", "C003", "Delhi", "2026-02-09", 0, 500.0),
                ("V004", "C005", "Mumbai", "2026-02-23", 1, 600.0),
                ("V005", "C006", "Pune", "2026-03-08", 0, 720.0),
                ("V006", "C007", "Ahmedabad", "2026-03-13", 1, 1280.0),
                ("V007", "C008", "Faridabad", "2026-03-19", 1, 3600.0),
                ("V008", "C004", "Bengaluru", "2026-04-01", 1, 900.0),
                ("V009", "C009", "Hyderabad", "2026-04-10", 1, 2200.0),
                ("V010", "C010", "Delhi", "2026-04-14", 1, 640.0),
                ("V011", "C011", "Pune", "2026-04-20", 1, 900.0),
                ("V012", "C012", "Hyderabad", "2026-05-23", 1, 1350.0),
                ("V013", "C006", "Pune", "2026-05-13", 1, 300.0),
                ("V014", "C007", "Ahmedabad", "2026-05-28", 0, 480.0),
            ]
            cur.executemany(
                "INSERT INTO dbo.store_visits (visit_id, customer_id, city, visit_date, converted, spend_estimate) VALUES (?, ?, ?, ?, ?, ?)",
                visits,
            )

        conn.commit()
        counts = {}
        for tbl in ("customers", "products", "orders", "store_visits"):
            counts[tbl] = cur.execute(f"SELECT COUNT(*) FROM dbo.{tbl}").fetchone()[0]
        return counts
    finally:
        conn.close()


if __name__ == "__main__":
    result = setup_database()
    print("SQL Server database ready:", result)
