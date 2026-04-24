"""
CAEIP Company User App
Compressed Air Energy Intelligence Platform

This Streamlit app allows company personnel to:
1. Upload a leak survey CSV, OR
2. Manually enter leak data one leak at a time
3. Calculate energy loss, annual cost loss, CO2 emissions, ROI, payback, and priority
4. Download ranked results as CSV

Run:
    pip install streamlit pandas
    streamlit run streamlit_company_user_app.py
"""

import streamlit as st
import pandas as pd

# ---------------------------------------------------------
# Engineering assumptions and model constants
# ---------------------------------------------------------

COEFFICIENTS_BY_PRESSURE_BAR = {
    5: {"A": 0.00010, "B": -0.0100, "C": 0.300},
    6: {"A": 0.00013, "B": -0.0120, "C": 0.360},
    7: {"A": 0.00016, "B": -0.0140, "C": 0.430},
    8: {"A": 0.00020, "B": -0.0170, "C": 0.520},
}

BASE_SPECIFIC_POWER_KW_PER_CFM = 0.20
DEFAULT_EMISSION_FACTOR_KG_CO2_PER_KWH = 0.452


# ---------------------------------------------------------
# Calculation functions
# ---------------------------------------------------------

def nearest_pressure_key(pressure_bar):
    return min(COEFFICIENTS_BY_PRESSURE_BAR.keys(), key=lambda p: abs(p - pressure_bar))


def estimate_mass_flow_kg_min(sound_db, pressure_bar):
    """
    Leakage model:
        m_dot = A*S^2 + B*S + C

    S = ultrasonic sound reading in dB
    pressure_bar = system pressure
    """
    coeff = COEFFICIENTS_BY_PRESSURE_BAR[nearest_pressure_key(pressure_bar)]
    A = coeff["A"]
    B = coeff["B"]
    C = coeff["C"]

    mass_flow = A * sound_db**2 + B * sound_db + C
    return max(mass_flow, 0.0)


def temperature_correction_factor(ambient_temp_c, reference_temp_c=20.0):
    """
    Simple air-density correction based on absolute temperature.
    """
    reference_k = reference_temp_c + 273.15
    actual_k = ambient_temp_c + 273.15
    return reference_k / actual_k


def kg_min_to_cfm(mass_flow_kg_min):
    """
    Approximate conversion for screening-level analysis.
    """
    return mass_flow_kg_min * 28.3


def equivalent_operating_hours(day_hours, night_hours, weekend_hours, night_load_factor, weekend_load_factor):
    """
    Converts operating schedule into equivalent full-load hours.
    """
    return day_hours + night_hours * night_load_factor + weekend_hours * weekend_load_factor


def weighted_load_factor(day_hours, night_hours, weekend_hours, night_load_factor, weekend_load_factor):
    total_hours = day_hours + night_hours + weekend_hours

    if total_hours == 0:
        return 0

    eq_hours = equivalent_operating_hours(
        day_hours,
        night_hours,
        weekend_hours,
        night_load_factor,
        weekend_load_factor
    )

    return eq_hours / total_hours


def adjusted_specific_power(base_specific_power, average_load_factor):
    """
    Adjusts compressor specific power for part-load inefficiency.
    """
    if average_load_factor >= 0.75:
        return base_specific_power
    elif average_load_factor >= 0.50:
        return base_specific_power * 1.10
    else:
        return base_specific_power * 1.25


def assign_priority(payback_years, annual_cost_loss_usd):
    if payback_years <= 0.50 or annual_cost_loss_usd >= 2000:
        return "High"
    elif payback_years <= 1.50 or annual_cost_loss_usd >= 750:
        return "Medium"
    else:
        return "Low"


def leak_growth_forecast(current_cost, growth_rate, year):
    return current_cost * ((1 + growth_rate) ** (year - 1))


def calculate_one_leak(row):
    day_hours = float(row["day_hours_per_year"])
    night_hours = float(row["night_hours_per_year"])
    weekend_hours = float(row["weekend_hours_per_year"])
    night_factor = float(row["night_load_factor"])
    weekend_factor = float(row["weekend_load_factor"])

    eq_hours = equivalent_operating_hours(
        day_hours,
        night_hours,
        weekend_hours,
        night_factor,
        weekend_factor
    )

    avg_load = weighted_load_factor(
        day_hours,
        night_hours,
        weekend_hours,
        night_factor,
        weekend_factor
    )

    specific_power = adjusted_specific_power(BASE_SPECIFIC_POWER_KW_PER_CFM, avg_load)

    mass_flow = estimate_mass_flow_kg_min(
        float(row["sound_db"]),
        float(row["pressure_bar"])
    )

    temp_factor = temperature_correction_factor(float(row["ambient_temp_c"]))
    corrected_mass_flow = mass_flow * temp_factor

    cfm = kg_min_to_cfm(corrected_mass_flow)
    power_loss_kw = cfm * specific_power
    energy_loss_kwh_year = power_loss_kw * eq_hours
    annual_cost_loss_usd = energy_loss_kwh_year * float(row["electricity_rate_usd_per_kwh"])
    co2_kg_year = energy_loss_kwh_year * DEFAULT_EMISSION_FACTOR_KG_CO2_PER_KWH

    repair_cost = float(row["repair_cost_usd"])
    payback_years = repair_cost / annual_cost_loss_usd if annual_cost_loss_usd > 0 else 0
    roi_percent = ((annual_cost_loss_usd - repair_cost) / repair_cost) * 100 if repair_cost > 0 else 0

    growth_rate = float(row["leak_growth_rate_per_year"])
    year_2_cost = leak_growth_forecast(annual_cost_loss_usd, growth_rate, 2)
    year_3_cost = leak_growth_forecast(annual_cost_loss_usd, growth_rate, 3)
    three_year_avoidable_cost = annual_cost_loss_usd + year_2_cost + year_3_cost

    return {
        "leak_id": row["leak_id"],
        "facility": row["facility"],
        "area": row["area"],
        "equipment": row["equipment"],
        "location": row["location"],
        "sound_db": float(row["sound_db"]),
        "pressure_bar": float(row["pressure_bar"]),
        "ambient_temp_c": float(row["ambient_temp_c"]),
        "equivalent_operating_hours": eq_hours,
        "average_load_factor": avg_load,
        "mass_flow_kg_min": mass_flow,
        "temperature_correction_factor": temp_factor,
        "corrected_mass_flow_kg_min": corrected_mass_flow,
        "leak_flow_cfm": cfm,
        "adjusted_specific_power_kw_per_cfm": specific_power,
        "power_loss_kw": power_loss_kw,
        "energy_loss_kwh_year": energy_loss_kwh_year,
        "annual_cost_loss_usd": annual_cost_loss_usd,
        "co2_kg_year": co2_kg_year,
        "repair_cost_usd": repair_cost,
        "payback_years": payback_years,
        "roi_percent": roi_percent,
        "year_2_cost_if_unrepaired_usd": year_2_cost,
        "year_3_cost_if_unrepaired_usd": year_3_cost,
        "three_year_avoidable_cost_usd": three_year_avoidable_cost,
        "priority": assign_priority(payback_years, annual_cost_loss_usd),
    }


def calculate_all_leaks(df):
    results = pd.DataFrame([calculate_one_leak(row) for _, row in df.iterrows()])
    results = results.sort_values("annual_cost_loss_usd", ascending=False)
    results.insert(0, "rank", range(1, len(results) + 1))

    numeric_cols = results.select_dtypes(include="number").columns
    results[numeric_cols] = results[numeric_cols].round(2)

    return results


# ---------------------------------------------------------
# Streamlit app layout
# ---------------------------------------------------------

st.set_page_config(
    page_title="CAEIP Company User App",
    layout="wide"
)

st.title("CAEIP Company User App")
st.subheader("Compressed Air Energy Intelligence Platform")

st.write(
    "Company personnel can upload a leak survey spreadsheet or manually enter leak data. "
    "The app calculates energy loss, cost loss, emissions, ROI, payback, and repair priority."
)

# Store manually entered data in session state
if "manual_leaks" not in st.session_state:
    st.session_state.manual_leaks = []


tab_upload, tab_manual, tab_template = st.tabs([
    "Upload CSV",
    "Manual Entry",
    "CSV Template"
])


# ---------------------------------------------------------
# Tab 1: CSV upload
# ---------------------------------------------------------

with tab_upload:
    st.header("Upload Leak Survey CSV")

    uploaded_file = st.file_uploader("Upload company leak survey CSV", type=["csv"])

    if uploaded_file:
        input_df = pd.read_csv(uploaded_file)

        st.subheader("Uploaded Data")
        st.dataframe(input_df, use_container_width=True)

        if st.button("Calculate Results from Uploaded CSV"):
            results_df = calculate_all_leaks(input_df)

            st.subheader("Management Summary")

            total_energy = results_df["energy_loss_kwh_year"].sum()
            total_cost = results_df["annual_cost_loss_usd"].sum()
            total_co2 = results_df["co2_kg_year"].sum()
            total_repair = results_df["repair_cost_usd"].sum()
            three_year_avoidable = results_df["three_year_avoidable_cost_usd"].sum()
            payback = total_repair / total_cost if total_cost > 0 else 0

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Annual Energy Loss", f"{total_energy:,.0f} kWh")
            c2.metric("Annual Cost Loss", f"${total_cost:,.0f}")
            c3.metric("Annual CO₂", f"{total_co2:,.0f} kg")
            c4.metric("Portfolio Payback", f"{payback:.2f} years")

            c5, c6 = st.columns(2)
            c5.metric("Estimated Repair Cost", f"${total_repair:,.0f}")
            c6.metric("3-Year Avoidable Cost", f"${three_year_avoidable:,.0f}")

            st.subheader("Ranked Repair Results")
            st.dataframe(results_df, use_container_width=True)

            st.download_button(
                "Download Results CSV",
                data=results_df.to_csv(index=False),
                file_name="caeip_company_results.csv",
                mime="text/csv"
            )


# ---------------------------------------------------------
# Tab 2: Manual entry
# ---------------------------------------------------------

with tab_manual:
    st.header("Manual Leak Entry")

    with st.form("manual_leak_form"):
        st.write("Enter one leak record below. Click **Add Leak** to save it to the project table.")

        col1, col2, col3 = st.columns(3)

        with col1:
            leak_id = st.text_input("Leak ID", value=f"L-{len(st.session_state.manual_leaks)+1:03d}")
            facility = st.text_input("Facility", value="OptiUsage Demo Plant")
            area = st.text_input("Area", value="Packaging")
            equipment = st.text_input("Equipment", value="Valve Bank")
            location = st.text_input("Location", value="Packaging line valve manifold")

        with col2:
            sound_db = st.number_input("Ultrasonic Reading (dB)", min_value=40.0, max_value=120.0, value=82.0)
            pressure_bar = st.number_input("System Pressure (bar)", min_value=3.0, max_value=12.0, value=7.0)
            ambient_temp_c = st.number_input("Ambient Temperature (°C)", min_value=-10.0, max_value=60.0, value=24.0)
            electricity_rate = st.number_input("Electricity Rate ($/kWh)", min_value=0.01, max_value=1.00, value=0.11)
            repair_cost = st.number_input("Estimated Repair Cost ($)", min_value=0.0, value=150.0)

        with col3:
            day_hours = st.number_input("Day Hours / Year", min_value=0.0, max_value=8760.0, value=4000.0)
            night_hours = st.number_input("Night Hours / Year", min_value=0.0, max_value=8760.0, value=1500.0)
            weekend_hours = st.number_input("Weekend Hours / Year", min_value=0.0, max_value=8760.0, value=500.0)
            night_load_factor = st.number_input("Night Load Factor", min_value=0.0, max_value=1.0, value=0.60)
            weekend_load_factor = st.number_input("Weekend Load Factor", min_value=0.0, max_value=1.0, value=0.30)
            leak_growth_rate = st.number_input("Leak Growth Rate / Year", min_value=0.0, max_value=1.0, value=0.10)

        submitted = st.form_submit_button("Add Leak")

        if submitted:
            new_leak = {
                "leak_id": leak_id,
                "facility": facility,
                "area": area,
                "equipment": equipment,
                "location": location,
                "sound_db": sound_db,
                "pressure_bar": pressure_bar,
                "day_hours_per_year": day_hours,
                "night_hours_per_year": night_hours,
                "weekend_hours_per_year": weekend_hours,
                "night_load_factor": night_load_factor,
                "weekend_load_factor": weekend_load_factor,
                "ambient_temp_c": ambient_temp_c,
                "electricity_rate_usd_per_kwh": electricity_rate,
                "repair_cost_usd": repair_cost,
                "leak_growth_rate_per_year": leak_growth_rate,
                "status": "Open"
            }

            st.session_state.manual_leaks.append(new_leak)
            st.success(f"Added leak {leak_id}")

    if st.session_state.manual_leaks:
        manual_df = pd.DataFrame(st.session_state.manual_leaks)

        st.subheader("Manual Leak List")
        st.dataframe(manual_df, use_container_width=True)

        col_a, col_b = st.columns(2)

        with col_a:
            if st.button("Calculate Manual Entry Results"):
                results_df = calculate_all_leaks(manual_df)

                st.subheader("Manual Entry Results")
                st.dataframe(results_df, use_container_width=True)

                total_energy = results_df["energy_loss_kwh_year"].sum()
                total_cost = results_df["annual_cost_loss_usd"].sum()
                total_co2 = results_df["co2_kg_year"].sum()
                total_repair = results_df["repair_cost_usd"].sum()
                three_year_avoidable = results_df["three_year_avoidable_cost_usd"].sum()

                st.subheader("Management Summary")
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Annual Energy Loss", f"{total_energy:,.0f} kWh")
                c2.metric("Annual Cost Loss", f"${total_cost:,.0f}")
                c3.metric("Annual CO₂", f"{total_co2:,.0f} kg")
                c4.metric("Repair Cost", f"${total_repair:,.0f}")

                st.metric("3-Year Avoidable Cost", f"${three_year_avoidable:,.0f}")

                st.download_button(
                    "Download Manual Results CSV",
                    data=results_df.to_csv(index=False),
                    file_name="caeip_manual_results.csv",
                    mime="text/csv"
                )

        with col_b:
            if st.button("Clear Manual Entries"):
                st.session_state.manual_leaks = []
                st.warning("Manual entries cleared. Refresh or add new leaks.")


# ---------------------------------------------------------
# Tab 3: CSV template
# ---------------------------------------------------------

with tab_template:
    st.header("CSV Template for Company Personnel")

    template_df = pd.DataFrame([
        {
            "leak_id": "L-001",
            "facility": "Example Manufacturing Plant",
            "area": "Packaging",
            "equipment": "Valve Bank",
            "location": "Packaging line valve manifold",
            "sound_db": 82,
            "pressure_bar": 7,
            "day_hours_per_year": 4000,
            "night_hours_per_year": 1500,
            "weekend_hours_per_year": 500,
            "night_load_factor": 0.60,
            "weekend_load_factor": 0.30,
            "ambient_temp_c": 24,
            "electricity_rate_usd_per_kwh": 0.11,
            "repair_cost_usd": 150,
            "leak_growth_rate_per_year": 0.10,
            "status": "Open"
        }
    ])

    st.write("Company personnel can fill this template and upload it in the **Upload CSV** tab.")
    st.dataframe(template_df, use_container_width=True)

    st.download_button(
        "Download Blank CSV Template",
        data=template_df.to_csv(index=False),
        file_name="caeip_company_input_template.csv",
        mime="text/csv"
    )

st.caption(
    "Note: This prototype uses screening-level engineering assumptions. "
    "Commercial deployment should calibrate coefficients with measured field data."
)
