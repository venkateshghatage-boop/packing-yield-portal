import hashlib
import hmac
import io
import os
import sqlite3
from datetime import datetime
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

try:
  import psycopg2
except ImportError:
  psycopg2 = None

st.set_page_config(
    page_title="Packing Material & Yield Portal", page_icon="📦", layout="wide"
)

DB_FILE = "packing_yield.db"


def get_database_url() -> str:
  try:
    if "DATABASE_URL" in st.secrets:
      return str(st.secrets["DATABASE_URL"]).strip()
  except Exception:
    pass
  return os.environ.get("DATABASE_URL", "").strip()


DATABASE_URL = get_database_url()
IS_POSTGRES = bool(DATABASE_URL)


def get_conn():
  if IS_POSTGRES:
    if psycopg2 is None:
      raise RuntimeError(
          "psycopg2-binary is missing. Add it to requirements.txt."
      )
    return psycopg2.connect(DATABASE_URL)
  conn = sqlite3.connect(DB_FILE, timeout=30)
  conn.execute("PRAGMA journal_mode=WAL;")
  return conn


def q(sql: str) -> str:
  return sql.replace("?", "%s") if IS_POSTGRES else sql


def read_df(sql: str, params: tuple = ()) -> pd.DataFrame:
  conn = get_conn()
  try:
    c = conn.cursor()
    c.execute(q(sql), params)
    rows = c.fetchall()
    cols = [desc[0] for desc in c.description] if c.description else []
    return pd.DataFrame(rows, columns=cols)
  finally:
    conn.close()


def hash_password(password: str, salt: str | None = None) -> str:
  if salt is None:
    salt = os.urandom(16).hex()
  dk = hashlib.pbkdf2_hmac(
      "sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000
  )
  return f"{salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
  try:
    salt, _ = stored_hash.split("$", 1)
    return hmac.compare_digest(hash_password(password, salt), stored_hash)
  except Exception:
    return False


@st.cache_resource
def init_db():
  conn = get_conn()
  c = conn.cursor()

  # 1. Users table (Admin + 6 Operators)
  c.execute("""CREATE TABLE IF NOT EXISTS users (
        user_id TEXT PRIMARY KEY,
        full_name TEXT NOT NULL,
        mobile TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        security_pin TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'Operator',
        is_active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT
    )""")

  c.execute("SELECT COUNT(*) FROM users")
  if c.fetchone()[0] == 0:
    now_str = str(datetime.now())
    default_users = [
        (
            "ADMIN",
            "Admin Supervisor",
            "9999999999",
            hash_password("admin123"),
            "9999",
            "Admin",
            1,
            now_str,
        ),
        (
            "OP01",
            "Operator 1",
            "9000000001",
            hash_password("user123"),
            "1001",
            "Operator",
            1,
            now_str,
        ),
        (
            "OP02",
            "Operator 2",
            "9000000002",
            hash_password("user123"),
            "1002",
            "Operator",
            1,
            now_str,
        ),
        (
            "OP03",
            "Operator 3",
            "9000000003",
            hash_password("user123"),
            "1003",
            "Operator",
            1,
            now_str,
        ),
        (
            "OP04",
            "Operator 4",
            "9000000004",
            hash_password("user123"),
            "1004",
            "Operator",
            1,
            now_str,
        ),
        (
            "OP05",
            "Operator 5",
            "9000000005",
            hash_password("user123"),
            "1005",
            "Operator",
            1,
            now_str,
        ),
        (
            "OP06",
            "Operator 6",
            "9000000006",
            hash_password("user123"),
            "1006",
            "Operator",
            1,
            now_str,
        ),
    ]
    c.executemany(
        q("INSERT INTO users VALUES (?, ?, ?, ?, ?, ?, ?, ?)"), default_users
    )

  # 2. SKU Master table
  c.execute("""CREATE TABLE IF NOT EXISTS sku_master (
        sku TEXT PRIMARY KEY,
        cfc_sap_code TEXT,
        material_code TEXT,
        material_name TEXT,
        uom TEXT,
        bom_per_mt REAL,
        map_rate REAL
    )""")

  c.execute("SELECT COUNT(*) FROM sku_master")
  if c.fetchone()[0] == 0:
    initial_skus = [
        ("11.5", "", "", "Carton - 11.5", "Nos", 40.6, 411.37),
        ("9", "", "", "Carton - 9", "Nos", 35.0, 411.37),
        ("180", "", "", "Carton - 180", "Nos", 55.5, 285.00),
        ("18", "", "", "Carton - 18", "Nos", 58333.0, 0.81),
        ("46", "", "", "Carton - 46", "Nos", 22065.0, 1.43),
        ("69-P", "", "", "Carton - 69-P", "Nos", 14710.0, 1.60),
        ("69", "", "", "Carton - 69", "Nos", 14710.0, 1.60),
        ("230", "", "", "Carton - 230", "Nos", 4413.0, 5.12),
        ("460", "", "", "Carton - 460", "Nos", 2206.0, 9.71),
    ]
    c.executemany(
        q("INSERT INTO sku_master VALUES (?, ?, ?, ?, ?, ?, ?)"), initial_skus
    )

  # 3. Daily Records table
  id_col = (
      "SERIAL PRIMARY KEY"
      if IS_POSTGRES
      else "INTEGER PRIMARY KEY AUTOINCREMENT"
  )
  c.execute(f"""CREATE TABLE IF NOT EXISTS daily_records (
        id {id_col},
        date TEXT,
        sku TEXT,
        cfc_sap_code TEXT,
        material_code TEXT,
        material TEXT,
        uom TEXT,
        opening REAL,
        issue_qty REAL,
        closing REAL,
        consumption REAL,
        production_mt REAL,
        bom REAL,
        std_consumption REAL,
        diff REAL,
        map_rate REAL,
        variance_rs REAL,
        yield_pct REAL,
        remarks TEXT,
        status TEXT,
        updated_at TEXT,
        entered_by TEXT,
        updated_by TEXT
    )""")

  if not IS_POSTGRES:
    c.execute("PRAGMA table_info(daily_records)")
    existing_cols = {row[1] for row in c.fetchall()}
    if "entered_by" not in existing_cols:
      c.execute("ALTER TABLE daily_records ADD COLUMN entered_by TEXT")
    if "updated_by" not in existing_cols:
      c.execute("ALTER TABLE daily_records ADD COLUMN updated_by TEXT")

  conn.commit()
  conn.close()
  return True


init_db()

# =========================================================
# LOGIN & FORGOT PASSWORD GATE
# =========================================================
if "current_user" not in st.session_state:
  st.session_state["current_user"] = None

if st.session_state["current_user"] is None:
  st.title("📦 Packing Consumption & Yield Portal")
  st.caption("Sign in with your User ID or registered Mobile Number")

  col_spacer1, col_auth, col_spacer2 = st.columns([1, 1.6, 1])
  with col_auth:
    tab_login, tab_reset = st.tabs(
        ["🔐 Login", "🔑 Forgot / Recreate Password"]
    )

    with tab_login:
      with st.form("login_form"):
        login_id = st.text_input(
            "User ID or Mobile Number",
            placeholder="e.g., OP01 or 9000000001",
        )
        login_pass = st.text_input("Password", type="password")
        login_btn = st.form_submit_button("Sign In", width="stretch")

        if login_btn:
          clean_id = login_id.strip()
          if not clean_id or not login_pass:
            st.error("❌ Enter both User ID / Mobile Number and Password.")
          else:
            conn = get_conn()
            c = conn.cursor()
            c.execute(
                q("""SELECT user_id, full_name, mobile, password_hash, role, is_active
                   FROM users
                   WHERE UPPER(user_id) = UPPER(?) OR mobile = ?"""),
                (clean_id, clean_id),
            )
            user_row = c.fetchone()
            conn.close()

            if user_row is None:
              st.error("❌ User ID or Mobile Number not found.")
            elif user_row[5] != 1:
              st.error(
                  "❌ This account is deactivated. Contact your Supervisor."
              )
            elif not verify_password(login_pass, user_row[3]):
              st.error("❌ Incorrect password.")
            else:
              st.session_state["current_user"] = {
                  "user_id": user_row[0],
                  "full_name": user_row[1],
                  "mobile": user_row[2],
                  "role": user_row[4],
              }
              st.rerun()

    with tab_reset:
      st.info(
          "Verify your **User ID**, **Registered Mobile Number**, and **4-Digit"
          " Security PIN** to create a new password."
      )
      with st.form("reset_password_form", clear_on_submit=True):
        r_user_id = st.text_input("User ID", placeholder="e.g., OP01")
        r_mobile = st.text_input(
            "Registered Mobile Number", placeholder="e.g., 9000000001"
        )
        r_pin = st.text_input(
            "4-Digit Security PIN", type="password", max_chars=6
        )
        r_new_pass = st.text_input("New Password", type="password")
        r_confirm_pass = st.text_input("Confirm New Password", type="password")
        reset_btn = st.form_submit_button("Recreate Password", width="stretch")

        if reset_btn:
          if not all(
              [r_user_id.strip(), r_mobile.strip(), r_pin.strip(), r_new_pass]
          ):
            st.error("❌ All fields are required.")
          elif len(r_new_pass) < 4:
            st.error("❌ New password must be at least 4 characters.")
          elif r_new_pass != r_confirm_pass:
            st.error("❌ New password and confirm password do not match.")
          else:
            conn = get_conn()
            c = conn.cursor()
            c.execute(
                q("""SELECT user_id FROM users
                   WHERE UPPER(user_id) = UPPER(?)
                     AND mobile = ?
                     AND security_pin = ?
                     AND is_active = 1"""),
                (r_user_id.strip(), r_mobile.strip(), r_pin.strip()),
            )
            matched = c.fetchone()
            if matched is None:
              conn.close()
              st.error(
                  "❌ Verification failed. Check your User ID, Mobile Number,"
                  " and Security PIN."
              )
            else:
              c.execute(
                  q("UPDATE users SET password_hash = ? WHERE user_id = ?"),
                  (hash_password(r_new_pass), matched[0]),
              )
              conn.commit()
              conn.close()
              st.success(
                  f"✅ Password updated for **{matched[0]}**! Switch to the"
                  " **Login** tab to sign in."
              )

  st.stop()

# =========================================================
# AUTHENTICATED PORTAL
# =========================================================
current_user = st.session_state["current_user"]
is_admin = current_user["role"] == "Admin"
user_stamp = f"{current_user['full_name']} ({current_user['user_id']})"

st.title("📦 Packing Consumption & Yield Management")

with st.sidebar:
  st.markdown(f"**👤 {current_user['full_name']}**")
  st.caption(
      f"ID: `{current_user['user_id']}` | Mobile: `{current_user['mobile']}` |"
      f" Role: **{current_user['role']}**"
  )
  if st.button("🚪 Logout", width="stretch"):
    st.session_state["current_user"] = None
    st.rerun()

  st.divider()
  nav_items = [
      "📊 Day-Wise Dashboard",
      "1️⃣ Step 1: Daily Stock Entry",
      "2️⃣ Step 2: 24-Hr Production Update",
      "⚙️ SKU Master (BOM & MAP)",
  ]
  if is_admin:
    nav_items.append("👥 User Management (Admin)")

  menu = st.radio("Navigation", nav_items)

  st.divider()
  with st.expander("🔑 Change My Password / PIN"):
    with st.form("self_update_creds", clear_on_submit=True):
      cur_pw = st.text_input("Current Password", type="password")
      new_pw = st.text_input("New Password (optional)", type="password")
      new_pin = st.text_input(
          "New Security PIN (optional)", type="password", max_chars=6
      )
      if st.form_submit_button("Update Credentials", width="stretch"):
        conn = get_conn()
        c = conn.cursor()
        c.execute(
            q("SELECT password_hash FROM users WHERE user_id = ?"),
            (current_user["user_id"],),
        )
        row = c.fetchone()
        if not row or not verify_password(cur_pw, row[0]):
          conn.close()
          st.error("❌ Current password is incorrect.")
        elif not new_pw and not new_pin.strip():
          conn.close()
          st.warning("Enter a new password or a new PIN to update.")
        else:
          if new_pw:
            if len(new_pw) < 4:
              conn.close()
              st.error("❌ Password must be at least 4 characters.")
              st.stop()
            c.execute(
                q("UPDATE users SET password_hash = ? WHERE user_id = ?"),
                (hash_password(new_pw), current_user["user_id"]),
            )
          if new_pin.strip():
            c.execute(
                q("UPDATE users SET security_pin = ? WHERE user_id = ?"),
                (new_pin.strip(), current_user["user_id"]),
            )
          conn.commit()
          conn.close()
          st.success("✅ Credentials updated!")

# =========================================================
# STEP 1: DAILY STOCK ENTRY
# =========================================================
if menu == "1️⃣ Step 1: Daily Stock Entry":
  st.subheader("Daily Opening, Issue & Closing Stock Entry")
  st.info(
      "Log daily physical stock movements here. Production (MT) can be updated"
      " after 24 hours in Step 2."
  )

  sku_df = read_df("SELECT * FROM sku_master")
  bulk_tab, single_tab = st.tabs(
      ["📋 All-SKU Bulk Entry", "1️⃣ Single SKU Entry"]
  )
  laminate_skus = ["11.5", "9", "180"]
  all_skus = sku_df["sku"].tolist()

  with bulk_tab:
    bulk_date_col, bulk_category_col = st.columns(2)
    with bulk_date_col:
      bulk_entry_date = st.date_input(
          "Date", datetime.today().date(), key="bulk_entry_date"
      )
    with bulk_category_col:
      bulk_category = st.radio(
          "Material Category",
          ["All SKUs", "Carton (Nos)", "Laminate (Kg)"],
          horizontal=True,
          key="bulk_material_category",
      )

    prefill_opening = st.checkbox(
        "Pre-fill Opening Stock from previous Closing Stock",
        key="bulk_prefill_opening",
    )
    allow_duplicates = st.checkbox(
        "Allow duplicate entry for same Date & SKU",
        key="bulk_allow_duplicates",
    )

    if bulk_category == "Carton (Nos)":
      bulk_skus = [sku for sku in all_skus if sku not in laminate_skus]
    elif bulk_category == "Laminate (Kg)":
      bulk_skus = [sku for sku in all_skus if sku in laminate_skus]
    else:
      bulk_skus = all_skus

    if not bulk_skus:
      st.warning("No SKUs available for this material category in SKU Master.")
    else:
      previous_closing = {}
      if prefill_opening:
        previous_df = read_df(
            "SELECT sku, uom, closing FROM daily_records WHERE date < ?"
            " ORDER BY date DESC, id DESC",
            (str(bulk_entry_date),),
        )
        for _, previous_row in previous_df.iterrows():
          key = (str(previous_row["sku"]), str(previous_row["uom"]))
          if key not in previous_closing and not pd.isna(
              previous_row["closing"]
          ):
            previous_closing[key] = float(previous_row["closing"])

      bulk_rows = []
      for _, sku_row in sku_df.iterrows():
        sku = str(sku_row["sku"])
        if sku not in bulk_skus:
          continue
        sku_uom = str(sku_row["uom"])
        material_description = (
            sku_row["material_name"]
            if sku_uom == "Nos"
            else f"Laminate - {sku}"
        )
        bulk_rows.append(
            {
                "SKU": sku,
                "UOM": sku_uom,
                "CFC SAP Code": sku_row["cfc_sap_code"],
                "Material Code": sku_row["material_code"],
                "Material Description": material_description,
                "Opening Stock": previous_closing.get((sku, sku_uom)),
                "Issue Qty": None,
                "Closing Stock": None,
                "Remarks": "",
            }
        )

      bulk_df = pd.DataFrame(bulk_rows)
      for quantity_column in ("Opening Stock", "Issue Qty", "Closing Stock"):
        bulk_df[quantity_column] = pd.Series(
            bulk_df[quantity_column], dtype="float64"
        )

      with st.form("bulk_stock_entry_form", clear_on_submit=True):
        edited_bulk_df = st.data_editor(
            bulk_df,
            column_config={
                "SKU": st.column_config.TextColumn("SKU"),
                "UOM": st.column_config.TextColumn("UOM"),
                "CFC SAP Code": st.column_config.TextColumn("CFC SAP Code"),
                "Material Code": st.column_config.TextColumn("Material Code"),
                "Material Description": st.column_config.TextColumn(
                    "Material Description"
                ),
                "Opening Stock": st.column_config.NumberColumn(
                    "Opening Stock",
                    min_value=0.0,
                    format="%.2f",
                    step=1.0,
                ),
                "Issue Qty": st.column_config.NumberColumn(
                    "Issue Qty",
                    min_value=0.0,
                    format="%.2f",
                    step=1.0,
                ),
                "Closing Stock": st.column_config.NumberColumn(
                    "Closing Stock",
                    min_value=0.0,
                    format="%.2f",
                    step=1.0,
                ),
                "Remarks": st.column_config.TextColumn("Remarks"),
            },
            disabled=[
                "SKU",
                "UOM",
                "CFC SAP Code",
                "Material Code",
                "Material Description",
            ],
            hide_index=True,
            width="stretch",
            height=max(420, 42 * (len(bulk_df) + 1)),
            alt="Daily opening, issue, and closing stock entry for all selected SKUs",
            key=(
                f"bulk_stock_editor_{bulk_entry_date}_"
                f"{bulk_category}_{prefill_opening}"
            ),
        )
        bulk_submitted = st.form_submit_button(
            "💾 Save All Filled SKUs", type="primary", width="stretch"
        )

      if bulk_submitted:
        filled_rows = []
        incomplete_skus = []
        negative_skus = []
        quantity_columns = ("Opening Stock", "Issue Qty", "Closing Stock")

        for _, edited_row in edited_bulk_df.iterrows():
          values = [edited_row[column] for column in quantity_columns]
          has_values = [not pd.isna(value) for value in values]
          if not any(has_values):
            continue
          if not all(has_values):
            incomplete_skus.append(str(edited_row["SKU"]))
            continue

          opening, issue_qty, closing = (float(value) for value in values)
          actual_consumption = round((opening + issue_qty) - closing, 2)
          if actual_consumption < 0:
            negative_skus.append(str(edited_row["SKU"]))

          filled_rows.append(
              {
                  "sku": str(edited_row["SKU"]),
                  "uom": str(edited_row["UOM"]),
                  "opening": opening,
                  "issue_qty": issue_qty,
                  "closing": closing,
                  "consumption": actual_consumption,
                  "remarks": (
                      ""
                      if pd.isna(edited_row["Remarks"])
                      else str(edited_row["Remarks"])
                  ),
              }
          )

        validation_failed = False
        if incomplete_skus:
          st.error(
              "Opening Stock, Issue Qty, and Closing Stock are required for "
              f"these SKUs: {', '.join(incomplete_skus)}. Type 0 if there is "
              "no quantity."
          )
          validation_failed = True
        if negative_skus:
          st.error(
              "Closing stock cannot exceed Opening + Issue Qty for these "
              f"SKUs: {', '.join(negative_skus)}."
          )
          validation_failed = True

        if not filled_rows and not incomplete_skus:
          st.warning(
              "Please enter Opening, Issue, and Closing for at least one SKU."
          )
        elif not validation_failed:
          duplicates = []
          sku_master_by_name = {
              str(row["sku"]): row for _, row in sku_df.iterrows()
          }
          conn = get_conn()
          try:
            with conn:
              cursor = conn.cursor()
              if not allow_duplicates:
                cursor.execute(
                    q("SELECT sku, uom FROM daily_records WHERE date = ?"),
                    (str(bulk_entry_date),),
                )
                existing_entries = {
                    (str(existing_sku), str(existing_uom))
                    for existing_sku, existing_uom in cursor.fetchall()
                }
                duplicates = [
                    row["sku"]
                    for row in filled_rows
                    if (row["sku"], row["uom"]) in existing_entries
                ]

              if not duplicates:
                insert_rows = []
                updated_at = str(datetime.now())
                for row in filled_rows:
                  sku_row = sku_master_by_name[row["sku"]]
                  material_description = (
                      sku_row["material_name"]
                      if row["uom"] == "Nos"
                      else f"Laminate - {row['sku']}"
                  )
                  insert_rows.append(
                      (
                          str(bulk_entry_date),
                          row["sku"],
                          sku_row["cfc_sap_code"],
                          sku_row["material_code"],
                          material_description,
                          row["uom"],
                          row["opening"],
                          row["issue_qty"],
                          row["closing"],
                          row["consumption"],
                          float(sku_row["bom_per_mt"]),
                          float(sku_row["map_rate"]),
                          row["remarks"],
                          updated_at,
                          user_stamp,
                          user_stamp,
                      )
                  )
                cursor.executemany(
                    q("""INSERT INTO daily_records (
                        date, sku, cfc_sap_code, material_code, material, uom,
                        opening, issue_qty, closing, consumption,
                        production_mt, bom, std_consumption, diff, map_rate,
                        variance_rs, yield_pct, remarks, status, updated_at,
                        entered_by, updated_by
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 0, 0, ?, 0, 0,
                        ?, 'Pending Production', ?, ?, ?)"""),
                    insert_rows,
                )
          finally:
            conn.close()

          if duplicates:
            st.error(
                "An entry already exists for this Date & SKU (SKU + UOM) on "
                f"{bulk_entry_date}: {', '.join(duplicates)}. Enable "
                "'Allow duplicate entry for same Date & SKU' to save duplicates."
            )
          else:
            st.success(
                f"✅ Saved {len(filled_rows)} SKU entries by {user_stamp}."
            )
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "SKU": row["sku"],
                            "UOM": row["uom"],
                            "Actual Consumption": row["consumption"],
                        }
                        for row in filled_rows
                    ]
                ),
                column_config={
                    "Actual Consumption": st.column_config.NumberColumn(
                        "Actual Consumption", format="%.2f"
                    )
                },
                hide_index=True,
                alt="Saved SKUs and calculated actual consumption",
            )

  with single_tab:
    col_sel1, col_sel2 = st.columns(2)
    with col_sel2:
      mat_type = st.radio(
          "Material Category",
          ["Carton (Nos)", "Laminate (Kg)"],
          horizontal=True,
          key="single_material_category",
      )
      uom = "Nos" if "Carton" in mat_type else "Kg"

    if "Laminate" in mat_type:
      sku_list = [s for s in all_skus if s in laminate_skus]
    else:
      sku_list = [s for s in all_skus if s not in laminate_skus]

    with col_sel1:
      entry_date = st.date_input(
          "Date", datetime.today(), key="single_entry_date"
      )
      selected_sku = st.selectbox("Select SKU", sku_list)

    if not sku_list:
      st.warning("No SKUs available for this material category in SKU Master.")
    else:
      sku_row = sku_df[sku_df["sku"] == selected_sku].iloc[0]

      with st.form("stock_entry_form", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        with c1:
          cfc_code = st.text_input(
              "CFC SAP Code", value=sku_row["cfc_sap_code"]
          )
          mat_code = st.text_input(
              "Material Code", value=sku_row["material_code"]
          )
        with c2:
          default_mat = (
              sku_row["material_name"]
              if uom == "Nos"
              else f"Laminate - {selected_sku}"
          )
          mat_desc = st.text_input("Material Description", value=default_mat)
          opening = st.number_input(
              f"Opening Stock ({uom})",
              min_value=0.0,
              value=None,
              placeholder="Enter quantity",
              format="%.2f",
          )
        with c3:
          issue_qty = st.number_input(
              f"Issue Qty ({uom})",
              min_value=0.0,
              value=None,
              placeholder="Enter quantity",
              format="%.2f",
          )
          closing = st.number_input(
              f"Closing Stock ({uom})",
              min_value=0.0,
              value=None,
              placeholder="Enter quantity",
              format="%.2f",
          )

        remarks = st.text_input("Remarks (Optional)")
        submitted = st.form_submit_button("Save Daily Stock Entry")

        if submitted:
          if opening is None or issue_qty is None or closing is None:
            st.error(
                "❌ Opening Stock, Issue Qty, and Closing Stock are required."
                " Enter 0 if there is no quantity."
            )
          else:
            actual_consumption = round((opening + issue_qty) - closing, 2)
            if actual_consumption < 0:
              st.error(
                  "❌ Closing stock cannot be greater than (Opening + Issue Qty)."
              )
            else:
              conn = get_conn()
              c = conn.cursor()
              c.execute(
                  q("""INSERT INTO daily_records (
                      date, sku, cfc_sap_code, material_code, material, uom,
                      opening, issue_qty, closing, consumption,
                      production_mt, bom, std_consumption, diff, map_rate,
                      variance_rs, yield_pct, remarks, status, updated_at,
                      entered_by, updated_by
                  ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 0, 0, ?, 0, 0,
                      ?, 'Pending Production', ?, ?, ?)"""),
                  (
                      str(entry_date),
                      selected_sku,
                      cfc_code,
                      mat_code,
                      mat_desc,
                      uom,
                      opening,
                      issue_qty,
                      closing,
                      actual_consumption,
                      float(sku_row["bom_per_mt"]),
                      float(sku_row["map_rate"]),
                      remarks,
                      str(datetime.now()),
                      user_stamp,
                      user_stamp,
                  ),
              )
              conn.commit()
              conn.close()
              st.success(
                  f"✅ Saved by {user_stamp}! Actual Consumption ="
                  f" {actual_consumption:,.2f} {uom}. Update Production MT after 24"
                  " hours."
              )

# =========================================================
# STEP 2: 24-HR PRODUCTION UPDATE
# =========================================================
elif menu == "2️⃣ Step 2: 24-Hr Production Update":
  st.subheader("Update Production (MT) After 24 Hours")

  pending_df = read_df(
      "SELECT * FROM daily_records WHERE status = 'Pending Production' ORDER BY"
      " date DESC, id DESC"
  )

  if pending_df.empty:
    st.success(
        "🎉 All entries are up to date! No pending 24-hour production records."
    )
  else:
    pending_df["label"] = (
        "ID #"
        + pending_df["id"].astype(str)
        + " | Date: "
        + pending_df["date"]
        + " | SKU: "
        + pending_df["sku"]
        + " | "
        + pending_df["material"]
        + " | Consumed: "
        + pending_df["consumption"].round(2).astype(str)
        + " "
        + pending_df["uom"]
    )
    selected_label = st.selectbox(
        "Select Pending Stock Entry", pending_df["label"].tolist()
    )
    rec = pending_df[pending_df["label"] == selected_label].iloc[0]

    st.markdown("#### Entry Summary")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Actual Consumption", f"{rec['consumption']:,.2f} {rec['uom']}")
    m2.metric("Default BOM (/MT)", f"{rec['bom']:,.2f}")
    m3.metric("MAP Rate (₹)", f"₹ {rec['map_rate']:,.2f}")
    m4.metric("Entry Date", rec["date"])
    if rec.get("entered_by"):
      st.caption(f"Logged by: **{rec['entered_by']}**")

    with st.form("prod_update_form"):
      c1, c2, c3 = st.columns(3)
      with c1:
        prod_mt = st.number_input(
            "Completed Production (MT)",
            min_value=0.0,
            value=None,
            placeholder="Enter completed production",
            format="%.4f",
        )
      with c2:
        bom_override = st.number_input(
            "BOM (Per MT)", value=float(rec["bom"]), format="%.2f"
        )
      with c3:
        map_override = st.number_input(
            "MAP Rate (₹)", value=float(rec["map_rate"]), format="%.2f"
        )

      new_remarks = st.text_input("Update Remarks", value=rec["remarks"] or "")
      calc_btn = st.form_submit_button("Calculate Yield & Complete Entry")

      if calc_btn:
        if prod_mt is None:
          st.error(
              "❌ Completed Production (MT) is required."
              " Enter 0 if there was no production."
          )
        else:
          std_cons = round(prod_mt * bom_override, 2)
          diff = round(std_cons - float(rec["consumption"]), 2)
          variance_rs = round(diff * map_override, 2)
          yield_pct = round(
              (std_cons / float(rec["consumption"]) * 100)
              if rec["consumption"] > 0
              else 100.0,
              2,
          )

          conn = get_conn()
          c = conn.cursor()
          c.execute(
              q("""UPDATE daily_records
                 SET production_mt = ?, bom = ?, std_consumption = ?,
                     diff = ?, map_rate = ?, variance_rs = ?, yield_pct = ?,
                     remarks = ?, status = 'Completed', updated_at = ?, updated_by = ?
                 WHERE id = ?"""),
              (
                  prod_mt,
                  bom_override,
                  std_cons,
                  diff,
                  map_override,
                  variance_rs,
                  yield_pct,
                  new_remarks,
                  str(datetime.now()),
                  user_stamp,
                  int(rec["id"]),
              ),
          )
          conn.commit()
          conn.close()
          st.success(
              f"✅ Updated by {user_stamp}! Yield: {yield_pct:.2f}% | Variance: ₹"
              f" {variance_rs:,.2f}"
          )
          st.rerun()

    if is_admin:
      st.divider()
      if st.button(
          f"🗑️ Delete This Entry (ID #{int(rec['id'])})", type="primary"
      ):
        conn = get_conn()
        c = conn.cursor()
        c.execute(
            q("DELETE FROM daily_records WHERE id = ?"), (int(rec["id"]),)
        )
        conn.commit()
        conn.close()
        st.success(f"🗑️ Deleted entry ID #{int(rec['id'])}!")
        st.rerun()

# =========================================================
# MODULE 3: DAY-WISE DASHBOARD & EXPORT
# =========================================================
elif menu == "📊 Day-Wise Dashboard":
  st.markdown(
      """
      <style>
      .dashboard-header {
        display:flex; align-items:center; justify-content:space-between;
        gap:1rem; padding:0.8rem 1.1rem; margin:0.15rem 0 0.8rem;
        border:1px solid rgba(148,163,184,.22); border-radius:14px;
        background:linear-gradient(115deg,rgba(30,41,59,.86),rgba(15,23,42,.65));
      }
      .dashboard-title {font-size:1.28rem;font-weight:700;line-height:1.3}
      .dashboard-subtitle {font-size:.82rem;color:#aab8ca;margin-top:.18rem}
      .live-badge,.status-badge {
        display:inline-block;padding:.22rem .58rem;border-radius:999px;
        font-size:.72rem;font-weight:650;white-space:nowrap;
      }
      .live-badge {color:#86efac;background:rgba(34,197,94,.12);border:1px solid rgba(34,197,94,.3)}
      .status-badge-complete {color:#86efac;background:rgba(34,197,94,.12)}
      .status-badge-pending {color:#fcd34d;background:rgba(245,158,11,.14)}
      .summary-bar {
        display:flex;flex-wrap:wrap;align-items:center;gap:.55rem 1.15rem;
        padding:.58rem .85rem;margin-bottom:1rem;border-radius:10px;
        background:rgba(30,41,59,.48);border:1px solid rgba(148,163,184,.13);
        color:#cbd5e1;font-size:.81rem;
      }
      .kpi-card {
        min-height:104px;padding:.9rem 1rem;margin:.1rem 0 .45rem;
        border:1px solid rgba(148,163,184,.2);border-radius:13px;
        background:linear-gradient(145deg,rgba(30,41,59,.82),rgba(15,23,42,.72));
        transition:border-color .18s ease,transform .18s ease,box-shadow .18s ease;
      }
      .kpi-card:hover {border-color:rgba(96,165,250,.58);transform:translateY(-2px);box-shadow:0 8px 24px rgba(2,6,23,.28)}
      .kpi-label {color:#aab8ca;font-size:.76rem;letter-spacing:.025em;margin-bottom:.4rem}
      .kpi-value {color:#f8fafc;font-size:1.32rem;font-weight:700;line-height:1.2}
      .kpi-detail {color:#94a3b8;font-size:.73rem;margin-top:.32rem}
      .quick-start-card {
        padding:1rem 1.1rem;border:1px solid rgba(96,165,250,.2);
        border-radius:14px;background:rgba(15,23,42,.55);height:100%;
      }
      .quick-start-step {color:#93c5fd;font-size:.72rem;font-weight:700;letter-spacing:.06em}
      .quick-start-title {font-size:.96rem;font-weight:650;margin:.35rem 0}
      .quick-start-text {color:#aab8ca;font-size:.8rem}
      </style>
      <div class="dashboard-header">
        <div>
          <div class="dashboard-title">📊 Day-Wise Dashboard</div>
          <div class="dashboard-subtitle">Executive production, yield &amp; material analytics</div>
        </div>
        <span class="live-badge">● LIVE SUMMARY</span>
      </div>
      """,
      unsafe_allow_html=True,
  )

  df = read_df("SELECT * FROM daily_records ORDER BY date DESC, id DESC")
  if df.empty:
    df["_date"] = pd.to_datetime(pd.Series(dtype="object"))
    df["_category"] = pd.Series(dtype="object")
  else:
    df["_date"] = pd.to_datetime(df["date"], errors="coerce")
    df["_category"] = df.apply(
        lambda row: (
            "Laminate (Kg)"
            if str(row.get("uom", "")).strip().lower() == "kg"
            or "laminate" in str(row.get("material", "")).lower()
            else "Carton (Nos)"
        ),
        axis=1,
    )
    for numeric_col in (
        "production_mt",
        "consumption",
        "std_consumption",
        "diff",
        "variance_rs",
        "yield_pct",
    ):
      df[numeric_col] = pd.to_numeric(df[numeric_col], errors="coerce").fillna(0)

  pending_all = df[df["status"] == "Pending Production"]
  latest_update = (
      pd.to_datetime(df["updated_at"], errors="coerce").max()
      if not df.empty
      else pd.NaT
  )
  latest_update_label = (
      latest_update.strftime("%d %b %Y")
      if pd.notna(latest_update)
      else "No updates yet"
  )
  st.markdown(
      f"""
      <div class="summary-bar">
        <span><strong>{len(df):,}</strong> total records</span>
        <span>Last updated: <strong>{latest_update_label}</strong></span>
        <span class="status-badge status-badge-complete">
          {int((df["status"] == "Completed").sum()):,} completed
        </span>
        <span class="status-badge status-badge-pending">
          {len(pending_all):,} pending 24-hr production
        </span>
      </div>
      """,
      unsafe_allow_html=True,
  )

  if df.empty:
    st.markdown("#### Your analytics workspace is ready")
    st.caption("Once stock entries are recorded, this dashboard will populate with live performance insights.")
    quick_cols = st.columns(3)
    quick_steps = [
        ("STEP 1", "Daily Stock Entry", "Record the date, SKU, and opening / issue / closing quantities."),
        ("STEP 2", "24-Hr Production Update", "Enter completed production after 24 hours to calculate yield and variance."),
        ("ANALYTICS", "Executive Dashboard", "Review production, consumption, yield, and material cost performance."),
    ]
    for col, (step, title, description) in zip(quick_cols, quick_steps):
      with col:
        st.markdown(
            f"""
            <div class="quick-start-card">
              <div class="quick-start-step">{step}</div>
              <div class="quick-start-title">{title}</div>
              <div class="quick-start-text">{description}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    st.info("Operators: begin with **1️⃣ Step 1: Daily Stock Entry** in the sidebar. Complete the production update in Step 2 to unlock yield analytics.")

  with st.expander("🔎 Smart Filters", expanded=True):
    filter_cols = st.columns(3)
    with filter_cols[0]:
      status_filter = st.selectbox(
          "Record status",
          ["Completed", "Pending Production", "All"],
          index=0,
          key="dashboard_status_filter",
      )
      date_preset = st.selectbox(
          "Quick date range",
          ["All Dates", "Last 7 Days", "Last 30 Days", "Custom Range"],
          key="dashboard_date_preset",
      )
    with filter_cols[1]:
      category_filter = st.selectbox(
          "Material category",
          ["All", "Carton (Nos)", "Laminate (Kg)"],
          key="dashboard_category_filter",
      )
      sku_options = sorted(df["sku"].dropna().astype(str).unique().tolist())
      sku_filter = st.multiselect(
          "SKU",
          options=sku_options,
          default=sku_options,
          key="dashboard_sku_filter",
      )
    with filter_cols[2]:
      operator_values = sorted(
          df["entered_by"].dropna().astype(str).unique().tolist()
      ) if not df.empty else []
      operator_options = ["All Operators"] + operator_values
      operator_filter = st.selectbox(
          "Operator (entered_by)",
          operator_options,
          key="dashboard_operator_filter",
      )
      from_date = to_date = None
      if date_preset == "Custom Range":
        date_col1, date_col2 = st.columns(2)
        with date_col1:
          from_date = st.date_input(
              "From", value=datetime.today().date(), key="dashboard_from_date"
          )
        with date_col2:
          to_date = st.date_input(
              "To", value=datetime.today().date(), key="dashboard_to_date"
          )

  if not df.empty and not (df["status"] == "Completed").any() and len(pending_all):
    st.info("There are only pending production records. Choose **Pending Production** in the status filter to review them.")
  if from_date is not None and to_date is not None and from_date > to_date:
    st.warning("The custom date range is invalid: the From date must be on or before the To date.")

  filtered_df = df.copy()
  if status_filter != "All":
    filtered_df = filtered_df[filtered_df["status"] == status_filter]
  if category_filter != "All":
    filtered_df = filtered_df[filtered_df["_category"] == category_filter]
  if sku_filter:
    filtered_df = filtered_df[filtered_df["sku"].astype(str).isin(sku_filter)]
  if operator_filter != "All Operators":
    filtered_df = filtered_df[
        filtered_df["entered_by"].fillna("").astype(str) == operator_filter
    ]
  if date_preset == "Last 7 Days":
    range_start = pd.Timestamp.today().normalize() - pd.Timedelta(days=6)
    filtered_df = filtered_df[filtered_df["_date"] >= range_start]
  elif date_preset == "Last 30 Days":
    range_start = pd.Timestamp.today().normalize() - pd.Timedelta(days=29)
    filtered_df = filtered_df[filtered_df["_date"] >= range_start]
  elif date_preset == "Custom Range" and from_date is not None and to_date is not None:
    if from_date <= to_date:
      filtered_df = filtered_df[
          filtered_df["_date"].dt.date.between(from_date, to_date)
      ]
    else:
      filtered_df = filtered_df.iloc[0:0]

  completed_df = filtered_df[filtered_df["status"] == "Completed"]
  pending_count = len(pending_all)
  total_production = completed_df["production_mt"].sum()
  actual_total = completed_df["consumption"].sum()
  standard_total = completed_df["std_consumption"].sum()
  weighted_yield = (
      standard_total / actual_total * 100
      if actual_total > 0
      else completed_df["yield_pct"].mean() if not completed_df.empty else 0
  )
  net_variance = completed_df["variance_rs"].sum()

  def render_kpi(column, label, value, detail="", color="#f8fafc"):
    column.markdown(
        f"""
        <div class="kpi-card">
          <div class="kpi-label">{label}</div>
          <div class="kpi-value" style="color:{color}">{value}</div>
          <div class="kpi-detail">{detail}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

  kpis = st.columns(5)
  render_kpi(kpis[0], "Total Production (MT)", f"{total_production:,.2f}", "Completed records in current view")
  yield_color = "#4ade80" if weighted_yield >= 100 else "#f87171"
  render_kpi(
      kpis[1],
      "Weighted / Avg Yield",
      f"{weighted_yield:,.2f}%",
      f"{weighted_yield - 100:+,.2f}% vs 100% target",
      yield_color,
  )
  variance_color = "#4ade80" if net_variance >= 0 else "#f87171"
  variance_detail = "Favorable / saving" if net_variance >= 0 else "Loss / over-consumption"
  render_kpi(
      kpis[2], "Net Variance (₹)", f"₹ {net_variance:,.2f}", variance_detail, variance_color
  )
  render_kpi(kpis[3], "Completed Records", f"{len(completed_df):,}", "In current view")
  pending_color = "#fbbf24" if pending_count else "#4ade80"
  render_kpi(
      kpis[4],
      "Pending 24-Hr Updates",
      f"{pending_count:,}",
      "Across all dates",
      pending_color,
  )

  overview_tab, sku_tab, ledger_tab, pending_tab = st.tabs(
      [
          "📈 Overview & Charts",
          "📦 SKU Summary",
          "📋 Detailed Ledger & Export",
          "⏳ Pending 24-Hr Queue",
      ]
  )

  def style_plot(fig, height=390):
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        height=height,
        margin=dict(l=12, r=12, t=48, b=12),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        hoverlabel=dict(bgcolor="#111827", font_color="#f8fafc"),
    )
    return fig

  with overview_tab:
    chart_col1, chart_col2 = st.columns(2)
    daily = completed_df.dropna(subset=["_date"]).groupby("_date", as_index=False).agg(
        variance=("variance_rs", "sum")
    ).sort_values("_date")
    if daily.empty:
      chart_col1.info("No completed, dated records are available for the daily variance chart.")
    else:
      daily["cumulative_variance"] = daily["variance"].cumsum()
      daily_fig = go.Figure()
      daily_fig.add_trace(
          go.Bar(
              x=daily["_date"],
              y=daily["variance"],
              name="Daily Variance",
              marker_color=[
                  "#22c55e" if value >= 0 else "#ef4444"
                  for value in daily["variance"]
              ],
              hovertemplate="%{x|%d %b %Y}<br>Variance: ₹ %{y:,.2f}<extra></extra>",
          )
      )
      daily_fig.add_trace(
          go.Scatter(
              x=daily["_date"],
              y=daily["cumulative_variance"],
              name="Cumulative Variance",
              mode="lines+markers",
              yaxis="y2",
              line=dict(color="#60a5fa", width=2),
              hovertemplate="%{x|%d %b %Y}<br>Cumulative: ₹ %{y:,.2f}<extra></extra>",
          )
      )
      daily_fig.update_layout(
          title="Daily Variance (₹) & Cumulative Trend",
          yaxis=dict(title="Daily Variance (₹)"),
          yaxis2=dict(title="Cumulative (₹)", overlaying="y", side="right", showgrid=False),
      )
      chart_col1.plotly_chart(style_plot(daily_fig), width="stretch", config={"responsive": True})

    sku_variance = completed_df.groupby("sku", as_index=False).agg(
        variance=("variance_rs", "sum")
    ).sort_values("variance", ascending=True)
    if sku_variance.empty:
      chart_col2.info("No completed records are available for the SKU variance chart.")
    else:
      sku_fig = go.Figure(
          go.Bar(
              x=sku_variance["variance"],
              y=sku_variance["sku"].astype(str),
              orientation="h",
              marker_color=[
                  "#ef4444" if value < 0 else "#22c55e"
                  for value in sku_variance["variance"]
              ],
              hovertemplate="SKU %{y}<br>Net variance: ₹ %{x:,.2f}<extra></extra>",
          )
      )
      sku_fig.update_layout(
          title="SKU-Wise Net Variance (₹)",
          xaxis_title="Variance (₹)",
          yaxis_title="SKU",
          yaxis=dict(autorange="reversed"),
      )
      chart_col2.plotly_chart(style_plot(sku_fig, max(390, 34 * len(sku_variance) + 110)), width="stretch", config={"responsive": True})

    chart_col3, chart_col4 = st.columns(2)
    yield_daily = completed_df.dropna(subset=["_date"]).groupby("_date", as_index=False).agg(
        actual=("consumption", "sum"),
        standard=("std_consumption", "sum"),
    ).sort_values("_date")
    if yield_daily.empty:
      chart_col3.info("No completed, dated records are available for the yield trend.")
    else:
      yield_daily["yield_pct"] = yield_daily.apply(
          lambda row: row["standard"] / row["actual"] * 100 if row["actual"] > 0 else 100,
          axis=1,
      )
      yield_fig = go.Figure()
      yield_fig.add_trace(
          go.Scatter(
              x=yield_daily["_date"],
              y=yield_daily["yield_pct"],
              name="Yield",
              mode="lines+markers",
              line=dict(color="#a78bfa", width=2.5),
              hovertemplate="%{x|%d %b %Y}<br>Yield: %{y:.2f}%<extra></extra>",
          )
      )
      yield_fig.add_hline(
          y=100,
          line_dash="dash",
          line_color="#fbbf24",
          annotation_text="100% Target",
          annotation_position="top left",
      )
      yield_fig.update_layout(title="Yield % Trend by Date", xaxis_title="Date", yaxis_title="Yield (%)")
      chart_col3.plotly_chart(style_plot(yield_fig), width="stretch", config={"responsive": True})

    uom_options = ["Nos", "Kg"]
    default_uom = "Kg" if category_filter == "Laminate (Kg)" else "Nos"
    with chart_col4:
      uom_filter = st.selectbox(
          "Consumption chart UOM",
          uom_options,
          index=uom_options.index(default_uom),
          key="dashboard_chart_uom",
      )
      uom_df = completed_df[completed_df["uom"].astype(str) == uom_filter]
      consumption_by_sku = uom_df.groupby("sku", as_index=False).agg(
          actual=("consumption", "sum"),
          standard=("std_consumption", "sum"),
      )
      if consumption_by_sku.empty:
        st.info(f"No completed records in {uom_filter} are available for this chart.")
      else:
        consumption_fig = go.Figure()
        consumption_fig.add_trace(
            go.Bar(
                x=consumption_by_sku["sku"].astype(str),
                y=consumption_by_sku["actual"],
                name=f"Actual ({uom_filter})",
                marker_color="#38bdf8",
                hovertemplate="SKU %{x}<br>Actual: %{y:,.2f} " + uom_filter + "<extra></extra>",
            )
        )
        consumption_fig.add_trace(
            go.Bar(
                x=consumption_by_sku["sku"].astype(str),
                y=consumption_by_sku["standard"],
                name=f"Standard ({uom_filter})",
                marker_color="#a78bfa",
                hovertemplate="SKU %{x}<br>Standard: %{y:,.2f} " + uom_filter + "<extra></extra>",
            )
        )
        consumption_fig.update_layout(
            title=f"Actual vs Standard Consumption ({uom_filter})",
            xaxis_title="SKU",
            yaxis_title=f"Consumption ({uom_filter})",
            barmode="group",
        )
        st.plotly_chart(style_plot(consumption_fig), width="stretch", config={"responsive": True})

  with sku_tab:
    sku_summary = completed_df.groupby(["sku", "uom"], as_index=False).agg(
        runs=("id", "count"),
        total_prod_mt=("production_mt", "sum"),
        actual_cons=("consumption", "sum"),
        std_cons=("std_consumption", "sum"),
        diff=("diff", "sum"),
        variance_rs=("variance_rs", "sum"),
    ).rename(
        columns={
            "sku": "SKU",
            "uom": "UOM",
            "runs": "Runs",
            "total_prod_mt": "Total Prod MT",
            "actual_cons": "Actual Cons",
            "std_cons": "Std Cons",
            "diff": "Diff",
            "variance_rs": "Variance ₹",
        }
    )
    if sku_summary.empty:
      st.info("No completed records match the current filters. SKU performance will appear here after production updates.")
    else:
      sku_summary["Yield %"] = sku_summary.apply(
          lambda row: (
              row["Std Cons"] / row["Actual Cons"] * 100
              if row["Actual Cons"] > 0
              else 100
          ),
          axis=1,
      )
      sku_summary = sku_summary[
          [
              "sku",
              "Runs",
              "Total Prod MT",
              "Actual Cons",
              "Std Cons",
              "Diff",
              "Yield %",
              "Variance ₹",
              "uom",
          ]
      ]
      st.dataframe(
          sku_summary,
          width="stretch",
          hide_index=True,
          column_config={
              "Runs": st.column_config.NumberColumn("Runs", format="%d"),
              "Total Prod MT": st.column_config.NumberColumn("Total Prod MT", format="%.2f"),
              "Actual Cons": st.column_config.NumberColumn("Actual Cons", format="%.2f"),
              "Std Cons": st.column_config.NumberColumn("Std Cons", format="%.2f"),
              "Diff": st.column_config.NumberColumn("Diff", format="%.2f"),
              "Yield %": st.column_config.ProgressColumn(
                  "Yield %",
                  format="%.2f%%",
                  min_value=0,
                  max_value=200,
              ),
              "Variance ₹": st.column_config.NumberColumn("Variance (₹)", format="₹ %.2f"),
          },
      )

  with ledger_tab:
    search_term = st.text_input(
        "Search remarks, material, SAP code, or operator",
        placeholder="Type to search the current filtered records",
        key="dashboard_ledger_search",
    )
    ledger_df = filtered_df.copy()
    if search_term.strip():
      searchable = (
          ledger_df[["remarks", "material", "cfc_sap_code", "entered_by"]]
          .fillna("")
          .astype(str)
          .agg(" ".join, axis=1)
      )
      ledger_df = ledger_df[
          searchable.str.contains(search_term.strip(), case=False, regex=False)
      ]

    if ledger_df.empty:
      st.info("No ledger records match the current filters and search.")
    else:
      ledger_columns = [
          "date",
          "id",
          "sku",
          "material",
          "cfc_sap_code",
          "material_code",
          "uom",
          "consumption",
          "production_mt",
          "std_consumption",
          "diff",
          "yield_pct",
          "variance_rs",
          "status",
          "remarks",
          "entered_by",
          "updated_by",
          "updated_at",
      ]
      ledger_display = ledger_df[ledger_columns].rename(
          columns={
              "date": "Date",
              "id": "Record ID",
              "sku": "SKU",
              "material": "Material",
              "cfc_sap_code": "SAP Code",
              "material_code": "Material Code",
              "uom": "UOM",
              "consumption": "Actual Cons",
              "production_mt": "Production (MT)",
              "std_consumption": "Std Cons",
              "diff": "Diff",
              "yield_pct": "Yield %",
              "variance_rs": "Variance (₹)",
              "status": "Status",
              "remarks": "Remarks",
              "entered_by": "Entered By",
              "updated_by": "Updated By",
              "updated_at": "Last Updated",
          }
      )
      st.dataframe(
          ledger_display,
          width="stretch",
          hide_index=True,
          column_config={
              "Record ID": st.column_config.NumberColumn("Record ID", format="%d"),
              "Actual Cons": st.column_config.NumberColumn("Actual Cons", format="%.2f"),
              "Production (MT)": st.column_config.NumberColumn("Production (MT)", format="%.4f"),
              "Std Cons": st.column_config.NumberColumn("Std Cons", format="%.2f"),
              "Diff": st.column_config.NumberColumn("Diff", format="%.2f"),
              "Yield %": st.column_config.ProgressColumn(
                  "Yield %",
                  format="%.2f%%",
                  min_value=0,
                  max_value=200,
              ),
              "Variance (₹)": st.column_config.NumberColumn("Variance (₹)", format="₹ %.2f"),
          },
      )
      excel_buf = io.BytesIO()
      with pd.ExcelWriter(excel_buf, engine="openpyxl") as writer:
        ledger_df.drop(columns=["_date", "_category"], errors="ignore").to_excel(
            writer, index=False, sheet_name="Packing_Yield"
        )
      download_cols = st.columns(2)
      with download_cols[0]:
        st.download_button(
            label="📥 Download Excel (.xlsx)",
            data=excel_buf.getvalue(),
            file_name=f"packing_yield_{datetime.today().strftime('%Y%m%d')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
        )
      with download_cols[1]:
        st.download_button(
            label="📥 Download CSV",
            data=ledger_df.drop(columns=["_date", "_category"], errors="ignore").to_csv(index=False).encode("utf-8"),
            file_name=f"packing_yield_{datetime.today().strftime('%Y%m%d')}.csv",
            mime="text/csv",
            width="stretch",
        )

    if is_admin:
      with st.expander("🗑️ Delete a Record (Admin only)", expanded=False):
        if df.empty:
          st.info("There are no records to delete.")
        else:
          row_labels = {
              int(row["id"]): (
                  f"ID #{int(row['id'])} | {row['date']} | SKU: {row['sku']} | "
                  f"{row['material']} ({row['status']})"
              )
              for _, row in df.iterrows()
          }
          record_to_delete = st.selectbox(
              "Select record to delete",
              options=list(row_labels.keys()),
              format_func=lambda record_id: row_labels[record_id],
              key="dashboard_delete_select",
          )
          if st.button("🗑️ Delete Record", type="primary", width="stretch"):
            conn = get_conn()
            c = conn.cursor()
            c.execute(
                q("DELETE FROM daily_records WHERE id = ?"),
                (int(record_to_delete),),
            )
            conn.commit()
            conn.close()
            st.success(f"🗑️ Deleted record ID #{int(record_to_delete)}.")
            st.rerun()

  with pending_tab:
    if pending_all.empty:
      st.success("🎉 The 24-hour production queue is clear.")
    else:
      queue = pending_all.copy()
      queue["Days Pending"] = (
          pd.Timestamp.today().normalize() - queue["_date"].dt.normalize()
      ).dt.days.clip(lower=0).fillna(0).astype(int)
      queue_display = queue[
          [
              "Days Pending",
              "date",
              "id",
              "sku",
              "material",
              "consumption",
              "uom",
              "entered_by",
              "remarks",
          ]
      ].rename(
          columns={
              "date": "Entry Date",
              "id": "Record ID",
              "sku": "SKU",
              "material": "Material",
              "consumption": "Consumption",
              "uom": "UOM",
              "entered_by": "Operator",
              "remarks": "Remarks",
          }
      ).sort_values(["Days Pending", "Entry Date"], ascending=[False, True])
      st.dataframe(
          queue_display,
          width="stretch",
          hide_index=True,
          column_config={
              "Days Pending": st.column_config.NumberColumn("Days Pending", format="%d"),
              "Record ID": st.column_config.NumberColumn("Record ID", format="%d"),
              "Consumption": st.column_config.NumberColumn("Consumption", format="%.2f"),
          },
      )

# =========================================================
# MODULE 4: SKU MASTER (BOM & MAP)
# =========================================================
elif menu == "⚙️ SKU Master (BOM & MAP)":
  st.subheader("SKU Master — BOM & MAP Rate Configuration")

  sku_master_df = read_df("SELECT * FROM sku_master ORDER BY sku")
  st.dataframe(sku_master_df, width="stretch", hide_index=True)

  if is_admin:
    st.markdown("#### Add or Update SKU")
    with st.form("sku_master_form", clear_on_submit=True):
      s1, s2, s3 = st.columns(3)
      with s1:
        new_sku = st.text_input("SKU Code (e.g., 11.5, 69-P)")
        new_cfc = st.text_input("CFC SAP Code")
      with s2:
        new_mat_code = st.text_input("Material Code")
        new_mat_name = st.text_input("Material Name")
      with s3:
        new_uom = st.selectbox("UOM", ["Nos", "Kg"])
        new_bom = st.number_input(
            "BOM per MT",
            min_value=0.0,
            value=None,
            placeholder="Enter BOM per MT",
            format="%.2f",
        )
        new_map = st.number_input(
            "MAP Rate (₹)",
            min_value=0.0,
            value=None,
            placeholder="Enter MAP rate",
            format="%.2f",
        )

      if st.form_submit_button("Save SKU"):
        if not new_sku.strip():
          st.error("❌ SKU Code is required.")
        elif new_bom is None or new_map is None:
          st.error("❌ BOM per MT and MAP Rate are required.")
        else:
          conn = get_conn()
          c = conn.cursor()
          c.execute(
              q("""INSERT INTO sku_master
                   (sku, cfc_sap_code, material_code, material_name, uom, bom_per_mt, map_rate)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT (sku) DO UPDATE SET
                     cfc_sap_code = EXCLUDED.cfc_sap_code,
                     material_code = EXCLUDED.material_code,
                     material_name = EXCLUDED.material_name,
                     uom = EXCLUDED.uom,
                     bom_per_mt = EXCLUDED.bom_per_mt,
                     map_rate = EXCLUDED.map_rate"""),
              (
                  new_sku.strip(),
                  new_cfc.strip(),
                  new_mat_code.strip(),
                  new_mat_name.strip() or f"Carton - {new_sku.strip()}",
                  new_uom,
                  float(new_bom),
                  float(new_map),
              ),
          )
          conn.commit()
          conn.close()
          st.success(f"✅ Saved SKU '{new_sku.strip()}'!")
          st.rerun()
  else:
    st.info("View-only mode. Contact Admin to modify BOM or MAP rates.")

# =========================================================
# MODULE 5: USER MANAGEMENT (ADMIN ONLY)
# =========================================================
elif menu == "👥 User Management (Admin)" and is_admin:
  st.subheader("👥 User Accounts & Password Management")
  st.info(
      "Manage the 6 operator accounts below. Update their real names, mobile"
      " numbers, Security PINs, or reset forgotten passwords anytime."
  )

  users_df = read_df(
      "SELECT user_id, full_name, mobile, security_pin, role, is_active,"
      " created_at FROM users ORDER BY role, user_id"
  )
  st.dataframe(users_df, width="stretch", hide_index=True)

  col_u1, col_u2 = st.columns(2)

  with col_u1:
    st.markdown("#### Edit Existing User / Reset Password")
    selected_uid = st.selectbox(
        "Select User ID", users_df["user_id"].tolist(), key="edit_user_select"
    )
    u_rec = users_df[users_df["user_id"] == selected_uid].iloc[0]

    with st.form("edit_user_form"):
      e_name = st.text_input("Full Name", value=u_rec["full_name"])
      e_mobile = st.text_input("Mobile Number", value=u_rec["mobile"])
      e_pin = st.text_input(
          "4-Digit Security PIN (for password reset)",
          value=u_rec["security_pin"],
          max_chars=6,
      )
      e_role = st.selectbox(
          "Role",
          ["Operator", "Admin"],
          index=0 if u_rec["role"] == "Operator" else 1,
      )
      e_active = st.checkbox(
          "Account Active", value=bool(int(u_rec["is_active"]))
      )
      e_new_pass = st.text_input(
          "Reset Password (leave blank to keep current password)",
          type="password",
      )

      if st.form_submit_button("Save User Changes", width="stretch"):
        if not e_name.strip() or not e_mobile.strip() or not e_pin.strip():
          st.error("❌ Name, Mobile Number, and Security PIN are required.")
        else:
          try:
            conn = get_conn()
            c = conn.cursor()
            c.execute(
                q("""UPDATE users
                   SET full_name = ?, mobile = ?, security_pin = ?, role = ?, is_active = ?
                   WHERE user_id = ?"""),
                (
                    e_name.strip(),
                    e_mobile.strip(),
                    e_pin.strip(),
                    e_role,
                    1 if e_active else 0,
                    selected_uid,
                ),
            )
            if e_new_pass:
              c.execute(
                  q("UPDATE users SET password_hash = ? WHERE user_id = ?"),
                  (hash_password(e_new_pass), selected_uid),
              )
            conn.commit()
            conn.close()
            st.success(f"✅ Updated user **{selected_uid}**!")
            st.rerun()
          except Exception as err:
            if (
                "unique" in str(err).lower()
                or "constraint" in str(err).lower()
            ):
              st.error(
                  "❌ That mobile number is already assigned to another user."
              )
            else:
              st.error(f"❌ Error updating user: {err}")

  with col_u2:
    st.markdown("#### Add New User Account")
    with st.form("add_user_form", clear_on_submit=True):
      n_uid = st.text_input("New User ID (e.g., OP07)")
      n_name = st.text_input("Full Name")
      n_mobile = st.text_input("Mobile Number")
      n_pin = st.text_input("4-Digit Security PIN", value="1234", max_chars=6)
      n_role = st.selectbox("Role", ["Operator", "Admin"])
      n_pass = st.text_input("Initial Password", type="password")

      if st.form_submit_button("Create User", width="stretch"):
        if not all([
            n_uid.strip(),
            n_name.strip(),
            n_mobile.strip(),
            n_pin.strip(),
            n_pass,
        ]):
          st.error("❌ All fields are required.")
        else:
          try:
            conn = get_conn()
            c = conn.cursor()
            c.execute(
                q("INSERT INTO users VALUES (?, ?, ?, ?, ?, ?, 1, ?)"),
                (
                    n_uid.strip().upper(),
                    n_name.strip(),
                    n_mobile.strip(),
                    hash_password(n_pass),
                    n_pin.strip(),
                    n_role,
                    str(datetime.now()),
                ),
            )
            conn.commit()
            conn.close()
            st.success(f"✅ Created account **{n_uid.strip().upper()}**!")
            st.rerun()
          except Exception as err:
            if (
                "unique" in str(err).lower()
                or "constraint" in str(err).lower()
            ):
              st.error("❌ User ID or Mobile Number already exists.")
            else:
              st.error(f"❌ Error creating user: {err}")