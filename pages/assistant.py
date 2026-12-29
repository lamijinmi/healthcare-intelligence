"""AI Research Assistant — Claude answers from validated analysis tools; guided mode needs no API key."""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from app import data_access as da
from app.ui.components import page_header
from app.ui.geo_state import current_geo
from services.assistant import SCOPES, AnalysisToolkit, PrivacyGuardError, ResearchAssistant
from services.geography import STATE_ABBRS_50_DC, state_name
from services.sources.clinicaltrials import STATUSES

page_header(
    "Platform · optional",
    "AI Research Assistant",
    "Ask questions about the loaded public datasets. Every number is computed by a fixed, validated query "
    "before the model explains it, and each answer cites its sources.",
)

settings = da.settings()
toolkit = AnalysisToolkit(da.engine(), da.specs(), trial_search=lambda s: da.search_trials(s))
geo = current_geo(da.settings().default_state)
default_state = geo if geo != "US" else "GA"

st.caption(
    "Privacy: only aggregated public statistics are sent to the model provider. The assistant cannot run code or "
    "free-form SQL, has no access to the optional MIMIC-IV adapter, and blocks questions that appear to contain "
    "personal identifiers."
)

scope = st.selectbox("Dataset", list(SCOPES), format_func=lambda k: SCOPES[k][0], key="ai_scope")

if settings.anthropic_api_key:
    import anthropic

    @st.cache_resource(show_spinner=False)
    def _client(key: str) -> anthropic.Anthropic:
        return anthropic.Anthropic(api_key=key, max_retries=2)

    assistant = ResearchAssistant(
        toolkit,
        _client(settings.anthropic_api_key),
        model=str(settings.assistant.get("model", "claude-opus-5-5")),
        effort=str(settings.assistant.get("effort", "medium")),
        max_rounds=int(settings.assistant.get("max_tool_rounds", 6)),
    )
    history: list[dict] = st.session_state.setdefault("ai_history", [])
    top = st.columns([4, 1])
    top[0].caption(f"Model: `{assistant.model}` · effort `{assistant.effort}` · refusal fallback enabled")
    if top[1].button("Clear chat", icon=":material/delete_sweep:", key="ai_clear"):
        st.session_state["ai_history"] = []
        st.rerun()
    for turn in history:
        with st.chat_message(turn["role"]):
            st.markdown(turn["content"])
            if turn.get("tools"):
                with st.expander(f"{len(turn['tools'])} analysis step(s) and sources"):
                    st.dataframe(pd.DataFrame(turn["tools"]), hide_index=True, width="stretch")
                    for src in turn.get("sources", []):
                        st.markdown(f"- [{src['title']}]({src['url']}) — ID `{src['dataset_id']}`, {src['period']}")
    examples = [
        "How does Georgia's adult diabetes prevalence compare with the U.S. over the last five years?",
        "Which Georgia counties have the highest age-adjusted obesity, and how uncertain are those estimates?",
        "Is county physical inactivity associated with diabetes prevalence nationally?",
        "How many recruiting hypertension trials have sites in Georgia, and who sponsors them?",
    ]
    st.caption("Try: " + " · ".join(f"*{e}*" for e in examples[:2]))
    question = st.chat_input("Ask about chronic disease, hospitals, Medicare spending or clinical trials…")
    if question:
        with st.chat_message("user"):
            st.markdown(question)
        prior = [{"role": t["role"], "content": t["content"]} for t in history][-8:]
        with st.chat_message("assistant"), st.spinner("Running validated analyses…"):
            try:
                answer = assistant.ask(question, history=prior, scope=scope)
            except PrivacyGuardError as exc:
                st.warning(str(exc))
                st.stop()
            except ValueError as exc:
                st.warning(str(exc))
                st.stop()
            except anthropic.AuthenticationError:
                st.error("The ANTHROPIC_API_KEY was rejected. Check the key in .env; guided mode below still works.")
                st.stop()
            except anthropic.RateLimitError:
                st.error("Rate limited by the model provider. Please wait a moment and try again.")
                st.stop()
            except anthropic.APIConnectionError:
                st.error("Could not reach the model provider. Check your network connection.")
                st.stop()
            except anthropic.APIStatusError as exc:
                st.error(f"The model provider returned an error ({exc.status_code}). No answer was generated.")
                st.stop()
            st.markdown(answer.text or "_No answer text returned._")
        tools = [
            {"tool": c.name, "inputs": json.dumps(c.params), "ok": c.ok, "error": c.error or ""}
            for c in answer.tool_calls
        ]
        history.append({"role": "user", "content": question})
        history.append({"role": "assistant", "content": answer.text, "tools": tools, "sources": answer.sources})
        st.rerun()
else:
    st.info(
        "AI narrative mode is off because no `ANTHROPIC_API_KEY` is set (add one to `.env` to enable it). "
        "You can still run the exact same validated analyses below — this is what the assistant calls behind the scenes.",
        icon=":material/key_off:",
    )

# ------------------------------------------------------------------ guided mode
st.subheader("Guided analysis (no API key required)", anchor=False)
tools = {t["name"]: t for t in toolkit.tool_definitions(scope)}
tool_name = st.selectbox("Analysis", list(tools), format_func=lambda n: n.replace("_", " ").capitalize(), key="ai_tool")
st.caption(tools[tool_name]["description"])
schema = tools[tool_name]["input_schema"]["properties"]
measures = da.places_measures()
measure_ids = measures["measure_id"].tolist() if not measures.empty else ["DIABETES"]
catalog = da.hospital_measure_catalog()
params: dict = {}
cols = st.columns(max(1, min(4, len(schema))))
states = sorted(STATE_ABBRS_50_DC, key=state_name)
for i, (name, spec) in enumerate(schema.items()):
    col = cols[i % len(cols)]
    key = f"ai_p_{tool_name}_{name}"
    if name == "state":
        options = (["US"] if "US for the national" in spec.get("description", "") else []) + states
        params[name] = col.selectbox(
            "State",
            options,
            index=options.index(default_state) if default_state in options else 0,
            key=key,
            format_func=lambda a: "United States" if a == "US" else state_name(a),
        )
    elif name in {"measure_id", "measure_a", "measure_b"} and tool_name != "hospital_measure_summary":
        default = {"measure_id": "DIABETES", "measure_a": "LPA", "measure_b": "DIABETES"}[name]
        params[name] = col.selectbox(
            name.replace("_", " ").capitalize(),
            measure_ids,
            index=measure_ids.index(default) if default in measure_ids else 0,
            key=key,
        )
    elif name == "measure_id":
        ids = catalog["measure_id"].tolist() if not catalog.empty else ["MORT_30_HF"]
        params[name] = col.selectbox(
            "CMS measure",
            ids,
            index=ids.index("MORT_30_HF") if "MORT_30_HF" in ids else 0,
            key=key,
            format_func=dict(zip(catalog["measure_id"], catalog["measure_name"].str.slice(0, 60), strict=True)).get
            if not catalog.empty
            else str,
        )
    elif "enum" in spec:
        params[name] = col.selectbox(name.replace("_", " ").capitalize(), spec["enum"], key=key)
    elif spec.get("type") == "integer":
        params[name] = int(col.number_input(f"{name.capitalize()} (0 = latest)", 0, 2100, 0, key=key))
    elif spec.get("type") == "array":
        params[name] = col.multiselect("Statuses", sorted(STATUSES), format_func=STATUSES.get, key=key)
    else:
        params[name] = col.text_input(
            name.replace("_", " ").capitalize(),
            value="type 2 diabetes" if name == "condition" else "",
            max_chars=120,
            key=key,
        )

if st.button("Run analysis", type="primary", icon=":material/play_arrow:", key="ai_run"):
    try:
        with st.spinner("Running…"):
            result = toolkit.execute(tool_name, params)
    except ValueError as exc:
        st.warning(f"Invalid input: {exc}")
    else:
        provenance = result.pop("provenance", [])
        st.json(result, expanded=2)
        for src in provenance:
            st.markdown(
                f"- Source: [{src['title']}]({src['url']}) — ID `{src['dataset_id']}` · {src['period']} · retrieved {src['retrieved_at'][:10]}"
            )
