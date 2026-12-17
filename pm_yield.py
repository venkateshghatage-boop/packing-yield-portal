import hashlib
import hmac
import io
import os
import sqlite3
from datetime import datetime
import pandas as pd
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

  col_sel1, col_sel2 = st.columns(2)
  with col_sel2:
    mat_type = st.radio(
        "Material Category",
        ["Carton (Nos)", "Laminate (Kg)"],
        horizontal=True,
    )
    uom = "Nos" if "Carton" in mat_type else "Kg"

  laminate_skus = ["11.5", "9", "180"]
  all_skus = sku_df["sku"].tolist()
  if "Laminate" in mat_type:
    sku_list = [s for s in all_skus if s in laminate_skus]
  else:
    sku_list = [s for s in all_skus if s not in laminate_skus]

  with col_sel1:
    entry_date = st.date_input("Date", datetime.today())
    selected_sku = st.selectbox("Select SKU", sku_list)

  if not sku_list:
    st.warning("No SKUs available for this material category in SKU Master.")
  else:
    sku_row = sku_df[sku_df["sku"] == selected_sku].iloc[0]

    with st.form("stock_entry_form", clear_on_submit=True):
      c1, c2, c3 = st.columns(3)
      with c1:
        cfc_code = st.text_input("CFC SAP Code", value=sku_row["cfc_sap_code"])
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
                    production_mt, bom, std_consumption, diff, map_rate, variance_rs, yield_pct,
                    remarks, status, updated_at, entered_by, updated_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 0, 0, ?, 0, 0, ?, 'Pending Production', ?, ?, ?)"""),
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
  st.subheader("Day-Wise Consumption, Yield & Variance Dashboard")

  df = read_df("SELECT * FROM daily_records ORDER BY date DESC, id DESC")

  if df.empty:
    st.warning(
        "No records found yet. Start by adding a record in Step 1: Daily Stock"
        " Entry."
    )
  else:
    f1, f2, f3 = st.columns(3)
    with f1:
      status_filter = st.selectbox(
          "Status", ["Completed", "Pending Production", "All"]
      )
    with f2:
      sku_filter = st.multiselect(
          "Filter by SKU",
          options=df["sku"].unique().tolist(),
          default=df["sku"].unique().tolist(),
      )
    with f3:
      date_options = ["All Dates"] + sorted(
          df["date"].astype(str).unique().tolist(), reverse=True
      )
      date_filter = st.selectbox("Filter by Date", date_options)

    filtered_df = df.copy()
    if status_filter != "All":
      filtered_df = filtered_df[filtered_df["status"] == status_filter]
    if sku_filter:
      filtered_df = filtered_df[filtered_df["sku"].isin(sku_filter)]
    if date_filter != "All Dates":
      filtered_df = filtered_df[filtered_df["date"].astype(str) == date_filter]

    k1, k2, k3 = st.columns(3)
    k1.metric("Records Shown", len(filtered_df))
    k2.metric(
        "Total Production (MT)", f"{filtered_df['production_mt'].sum():,.2f}"
    )
    k3.metric(
        "Net Variance (₹)", f"₹ {filtered_df['variance_rs'].sum():,.2f}"
    )

    st.dataframe(filtered_df, width="stretch", hide_index=True)

    # Export filtered data
    try:
      excel_buf = io.BytesIO()
      with pd.ExcelWriter(excel_buf, engine="openpyxl") as writer:
        filtered_df.to_excel(writer, index=False, sheet_name="Packing_Yield")
      st.download_button(
          label="📥 Download Excel Report",
          data=excel_buf.getvalue(),
          file_name=f"packing_yield_{datetime.today().strftime('%Y%m%d')}.xlsx",
          mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      )
    except ImportError:
      st.download_button(
          label="📥 Download CSV Report",
          data=filtered_df.to_csv(index=False).encode("utf-8"),
          file_name=f"packing_yield_{datetime.today().strftime('%Y%m%d')}.csv",
          mime="text/csv",
      )

    if is_admin:
      st.divider()
      st.markdown("#### Delete a Record (Admin Only)")
      del_col1, del_col2 = st.columns([3, 1], vertical_alignment="bottom")
      with del_col1:
        row_labels = {
            int(row["id"]): (
                f"ID #{int(row['id'])} | {row['date']} | SKU: {row['sku']} |"
                f" {row['material']} ({row['status']})"
            )
            for _, row in df.iterrows()
        }
        record_to_delete = st.selectbox(
            "Select record to delete",
            options=list(row_labels.keys()),
            format_func=lambda x: row_labels[x],
            key="dashboard_delete_select",
        )
      with del_col2:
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