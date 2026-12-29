"""Catalog of every dataset the platform ingests, with methodology notes.

IDs come from settings.yaml; descriptive text lives here so the Sources page,
exports and the AI assistant cite datasets consistently.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.config import Settings


@dataclass(frozen=True, slots=True)
class DatasetSpec:
    key: str
    source: str  # CDC | CMS | ClinicalTrials.gov | Census
    group: str  # refresh group: cdc | cms | ctgov
    dataset_id: str
    title: str
    table: str
    api_endpoint: str
    landing_page: str
    dictionary_url: str
    geography: str
    period: str
    methodology: str
    terms: str


CDC_TERMS = "CDC open data (public domain unless noted); cite CDC as the source."
CMS_TERMS = "CMS public use data; aggregated, de-identified. Cite CMS as the source."
CTGOV_TERMS = "ClinicalTrials.gov public registry data (NLM); see clinicaltrials.gov/about-site/terms-conditions."


def dataset_specs(settings: Settings) -> dict[str, DatasetSpec]:
    cdc = settings.cdc
    domain = cdc["domain"]
    pdc = settings.cms["provider_data"]
    api = settings.cms["data_api"]
    ct = settings.clinicaltrials
    measures = pdc["measure_datasets"]
    places_id = cdc["places_county"]["dataset_id"]
    cdi_id = cdc["cdi"]["dataset_id"]
    dict_id = cdc["places_dictionary"]["dataset_id"]

    specs = [
        DatasetSpec(
            key="cdc_places_county",
            source="CDC",
            group="cdc",
            dataset_id=places_id,
            title=f"PLACES: Local Data for Better Health, County Data ({cdc['places_county']['release']} release)",
            table="cdc_places_county",
            api_endpoint=f"https://{domain}/resource/{places_id}.json",
            landing_page=f"https://{domain}/d/{places_id}",
            dictionary_url="https://www.cdc.gov/places/methodology/index.html",
            geography="U.S. counties (5-digit FIPS)",
            period="BRFSS survey year shown per measure (most 2023; some biennial measures 2022)",
            methodology=(
                "Model-based small-area estimates (multilevel regression and poststratification) from BRFSS, "
                "Census population estimates and ACS. Estimates are modeled, not direct survey counts. Per the "
                "CDC PLACES FAQ, time is not a variable in the county model, so county estimates cannot be used "
                "to assess county-level trends (state trends here come from CDI instead). Crude prevalence "
                "estimates burden in the actual population; age-adjusted prevalence is for comparing places "
                "with different age structures."
            ),
            terms=CDC_TERMS,
        ),
        DatasetSpec(
            key="cdc_places_dictionary",
            source="CDC",
            group="cdc",
            dataset_id=dict_id,
            title="PLACES and 500 Cities: Data Dictionary",
            table="cdc_places_measures",
            api_endpoint=f"https://{domain}/resource/{dict_id}.json",
            landing_page=f"https://{domain}/d/{dict_id}",
            dictionary_url=f"https://{domain}/d/{dict_id}",
            geography="n/a (measure definitions)",
            period="Definitions across releases",
            methodology="Official measure names, categories and BRFSS collection frequency.",
            terms=CDC_TERMS,
        ),
        DatasetSpec(
            key="cdc_cdi_state",
            source="CDC",
            group="cdc",
            dataset_id=cdi_id,
            title="U.S. Chronic Disease Indicators (CDI)",
            table="cdc_cdi_state",
            api_endpoint=f"https://{domain}/resource/{cdi_id}.json",
            landing_page=f"https://{domain}/d/{cdi_id}",
            dictionary_url="https://www.cdc.gov/cdi/",
            geography="U.S. states, DC, territories and national (state FIPS)",
            period="Annual BRFSS years (2019-2023 for most indicators; some biennial)",
            methodology=(
                "Direct BRFSS survey estimates with 95% confidence intervals, using consensus indicator "
                "definitions (CDC, CSTE, NACDD) designed for comparison across states and years. Only the "
                "overall population stratum is ingested. Overlapping CIs mean year-to-year changes may "
                "not be significant."
            ),
            terms="Open Data Commons Open Database License (ODbL) per dataset metadata; cite CDC.",
        ),
        DatasetSpec(
            key="cms_hospital_general",
            source="CMS",
            group="cms",
            dataset_id=pdc["hospital_general"],
            title="Hospital General Information",
            table="cms_hospitals",
            api_endpoint=f"{pdc['base_url']}/datastore/query/{pdc['hospital_general']}/0",
            landing_page=f"https://data.cms.gov/provider-data/dataset/{pdc['hospital_general']}",
            dictionary_url="https://data.cms.gov/provider-data/sites/default/files/data_dictionaries/hospital/HOSPITAL_Data_Dictionary.pdf",
            geography="Medicare-registered hospitals (CMS Certification Number)",
            period="Current Care Compare release; star ratings use multi-year measure periods",
            methodology=(
                "Overall star rating (1-5) summarizes up to 5 measure groups (mortality, safety, readmission, "
                "patient experience, timely & effective care). Hospitals without enough measures are unrated."
            ),
            terms=CMS_TERMS,
        ),
        DatasetSpec(
            key="cms_complications_deaths",
            source="CMS",
            group="cms",
            dataset_id=measures["complications_deaths"],
            title="Complications and Deaths - Hospital",
            table="cms_hospital_measures",
            api_endpoint=f"{pdc['base_url']}/datastore/query/{measures['complications_deaths']}/0",
            landing_page=f"https://data.cms.gov/provider-data/dataset/{measures['complications_deaths']}",
            dictionary_url="https://data.cms.gov/provider-data/sites/default/files/data_dictionaries/hospital/HOSPITAL_Data_Dictionary.pdf",
            geography="Hospitals (CCN)",
            period="Measure-specific start/end dates stored with each score",
            methodology=(
                "Risk-standardized mortality and complication rates and AHRQ PSI indicators. "
                "'Compared to national' is CMS's statistical categorization; scores are not comparable across measures."
            ),
            terms=CMS_TERMS,
        ),
        DatasetSpec(
            key="cms_unplanned_visits",
            source="CMS",
            group="cms",
            dataset_id=measures["unplanned_visits"],
            title="Unplanned Hospital Visits - Hospital",
            table="cms_hospital_measures",
            api_endpoint=f"{pdc['base_url']}/datastore/query/{measures['unplanned_visits']}/0",
            landing_page=f"https://data.cms.gov/provider-data/dataset/{measures['unplanned_visits']}",
            dictionary_url="https://data.cms.gov/provider-data/sites/default/files/data_dictionaries/hospital/HOSPITAL_Data_Dictionary.pdf",
            geography="Hospitals (CCN)",
            period="Measure-specific start/end dates stored with each score",
            methodology="Risk-standardized readmission rates and excess days in acute care after discharge.",
            terms=CMS_TERMS,
        ),
        DatasetSpec(
            key="cms_spending_per_beneficiary",
            source="CMS",
            group="cms",
            dataset_id=measures["spending_per_beneficiary"],
            title="Medicare Spending Per Beneficiary - Hospital",
            table="cms_hospital_measures",
            api_endpoint=f"{pdc['base_url']}/datastore/query/{measures['spending_per_beneficiary']}/0",
            landing_page=f"https://data.cms.gov/provider-data/dataset/{measures['spending_per_beneficiary']}",
            dictionary_url="https://data.cms.gov/provider-data/sites/default/files/data_dictionaries/hospital/HOSPITAL_Data_Dictionary.pdf",
            geography="Hospitals (CCN)",
            period="Calendar-year episode window stored with each score",
            methodology="Ratio of a hospital's episode spending to the national median (1.00 = national median).",
            terms=CMS_TERMS,
        ),
        DatasetSpec(
            key="cms_emergency_wait",
            source="CMS",
            group="cms",
            dataset_id=measures["timely_care"],
            title="Timely and Effective Care - Hospital",
            table="cms_hospital_measures",
            api_endpoint=f"{pdc['base_url']}/datastore/query/{measures['timely_care']}/0",
            landing_page=f"https://data.cms.gov/provider-data/dataset/{measures['timely_care']}",
            dictionary_url="https://data.cms.gov/provider-data/sites/default/files/data_dictionaries/hospital/HOSPITAL_Data_Dictionary.pdf",
            geography="Hospitals (CCN)",
            period="Measure-specific start/end dates stored with each score",
            methodology=(
                "Only measure OP-18b is loaded: the median minutes patients spent in the emergency department before "
                "going home. It also shows which hospitals have an emergency department, because CMS's own "
                "yes/no field says No for many hospitals that report these times."
            ),
            terms=CMS_TERMS,
        ),
        DatasetSpec(
            key="cms_geo_variation",
            source="CMS",
            group="cms",
            dataset_id=api["geographic_variation"],
            title="Medicare Geographic Variation - by National, State & County",
            table="cms_geo_variation",
            api_endpoint=f"{api['base_url']}/dataset/{api['geographic_variation']}/data",
            landing_page="https://data.cms.gov/summary-statistics-on-use-and-payments/medicare-geographic-comparisons/medicare-geographic-variation-by-national-state-county",
            dictionary_url="https://data.cms.gov/resources/medicare-geographic-variation-methodology",
            geography="National, states (USPS) and counties (5-digit FIPS)",
            period="Calendar years 2014-2024 (all-ages rows only)",
            methodology=(
                "Original (fee-for-service) Medicare beneficiaries with Parts A and B. Standardized payments remove "
                "geographic price adjustments; actual payments include them. Small cells are suppressed. "
                "Medicare Advantage enrollees are excluded from spending measures."
            ),
            terms=CMS_TERMS,
        ),
        DatasetSpec(
            key="cms_inpatient_provider",
            source="CMS",
            group="cms",
            dataset_id=api["inpatient_by_provider"],
            title="Medicare Inpatient Hospitals - by Provider",
            table="cms_inpatient_provider",
            api_endpoint=f"{api['base_url']}/dataset/{api['inpatient_by_provider']}/data",
            landing_page="https://data.cms.gov/provider-summary-by-type-of-service/medicare-inpatient-hospitals/medicare-inpatient-hospitals-by-provider",
            dictionary_url="https://data.cms.gov/resources/medicare-inpatient-hospitals-by-provider-data-dictionary",
            geography="Inpatient hospitals (CCN)",
            period="Latest data year published (year parsed from the CMS file name)",
            methodology=(
                "Original Medicare Part A inpatient discharges, payments and covered days for IPPS hospitals. "
                "Excludes Medicare Advantage. Linked to hospital quality data only via CMS Certification Number."
            ),
            terms=CMS_TERMS,
        ),
        DatasetSpec(
            key="ctgov_studies",
            source="ClinicalTrials.gov",
            group="ctgov",
            dataset_id="api/v2/studies",
            title="ClinicalTrials.gov registered studies (API v2)",
            table="ct_studies",
            api_endpoint=f"{ct['base_url']}/studies",
            landing_page="https://clinicaltrials.gov/data-api/api",
            dictionary_url="https://clinicaltrials.gov/data-api/about-api/study-data-structure",
            geography="Study sites (facility city/state/country as registered)",
            period="Registry snapshot at the /version dataTimestamp",
            methodology=(
                "Sponsor-reported registry records. Counts reflect registered studies matching the search, not "
                "evidence quality. Site lists may be incomplete; enrollment can be estimated or actual."
            ),
            terms=CTGOV_TERMS,
        ),
    ]
    return {s.key: s for s in specs}


CENSUS_SOURCE = {
    "title": "TIGERweb State_County MapServer (county boundaries)",
    "source": "U.S. Census Bureau",
    "landing_page": "https://tigerweb.geo.census.gov/tigerwebmain/TIGERweb_main.html",
    "use": "Map geometry only — joined to statistics by 5-digit county GEOID (FIPS).",
}

PDC_MEASURE_KEYS = (
    "cms_complications_deaths",
    "cms_unplanned_visits",
    "cms_spending_per_beneficiary",
    "cms_emergency_wait",
)

# Datasets loaded for one measure only. The rest of Timely and Effective Care is not used.
PDC_MEASURE_FILTER = {"cms_emergency_wait": "OP_18b"}

# Units for CMS hospital measures, keyed by measure-id prefix (most specific first).
# Every measure loaded is an adverse outcome, a wait or a spending ratio: lower = better.
_MEASURE_UNITS: tuple[tuple[str, str], ...] = (
    ("MSPB", "ratio to the national median episode spending (1.00 = national median)"),
    ("PSI_90", "composite ratio of observed to expected adverse events (1.00 = expected)"),
    ("PSI_", "rate per 1,000 eligible discharges"),
    ("EDAC_", "excess days in acute care per 100 discharges (negative = fewer days than expected)"),
    ("OP_18", "minutes"),
    ("OP_32", "unplanned visits per 1,000 colonoscopies"),
    ("OP_35", "risk-standardized rate per 100 patients receiving outpatient chemotherapy"),
    ("OP_36", "ratio of observed to expected unplanned visits (1.00 = expected)"),
    ("MORT_", "30-day risk-standardized death rate (%)"),
    ("READM_", "30-day risk-standardized readmission rate (%)"),
    ("COMP_", "risk-standardized complication rate (%)"),
    ("ISCMR", "30-day risk-standardized death rate after surgical complications; CMS doesn't state the unit"),
    ("Hybrid_", "risk-standardized rate (%)"),
)


def hospital_measure_semantics(measure_id: str) -> dict[str, str]:
    """Unit and direction for a CMS hospital measure (for chart axes and assistant outputs)."""
    unit = next((u for prefix, u in _MEASURE_UNITS if str(measure_id).startswith(prefix)), "see CMS data dictionary")
    return {
        "unit": unit,
        "direction": "lower values are better (fewer adverse events, shorter waits or lower spending)",
    }
