"""
Monitora — Mesa de Commodities · Banco Alpha Trading
Dashboard principal: visão consolidada da carteira em tempo real.
"""

import sys, os
sys.path.insert(0, os.path.dirname(__file__))

import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px
from datetime import datetime

from src.config import PORTFOLIO, RISK_FREE_RATE, TICKER_NAMES, TRADING_DAYS
from src.data import fetch_prices, log_returns, annualised_vol, current_prices, vol_regime
from src.pricing import black_scholes, black76

st.set_page_config(
    page_title="Monitora · Alpha Trading",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Estilo ─────────────────────────────────────────────────────────────────────
st.markdown("""
<style>
.metric-card{background:#1e2130;border-radius:10px;padding:16px;text-align:center;}
.metric-label{color:#9ca3af;font-size:12px;font-weight:600;letter-spacing:1px;}
.metric-value{color:#f9fafb;font-size:28px;font-weight:700;margin:4px 0;}
.metric-delta-pos{color:#10b981;font-size:13px;}
.metric-delta-neg{color:#ef4444;font-size:13px;}
.section-header{font-size:18px;font-weight:700;color:#6366f1;border-bottom:1px solid #374151;padding-bottom:6px;margin:18px 0 10px 0;}
</style>
""", unsafe_allow_html=True)

# ── Sidebar ────────────────────────────────────────────────────────────────────
with st.sidebar:
    st.image("https://img.shields.io/badge/Alpha%20Trading-Mesa%20Commodities-6366f1?style=flat-square", width=220)
    st.markdown("---")
    period = st.selectbox("Período histórico", ["1y", "2y", "3y", "5y"], index=1)
    r      = st.slider("Taxa livre de risco (%)", 2.0, 8.0, RISK_FREE_RATE * 100, 0.25) / 100
    n_mc   = st.select_slider("Simulações Monte Carlo", [1000, 5000, 10000, 50000], value=10000)
    st.markdown("---")
    st.caption(f"Atualizado: {datetime.now().strftime('%d/%m/%Y %H:%M')}")
    st.caption("Prof. João Luiz Chela · 2026")

# ── Carregamento de dados ──────────────────────────────────────────────────────
with st.spinner("Carregando dados de mercado…"):
    prices  = fetch_prices(period)
    returns = log_returns(prices)
    vols    = annualised_vol(returns)
    spots   = current_prices(prices)
    regimes = vol_regime(returns)

st.session_state['prices']  = prices
st.session_state['returns'] = returns
st.session_state['vols']    = vols
st.session_state['spots']   = spots
st.session_state['r']       = r
st.session_state['n_mc']    = n_mc

# ── Cabeçalho ──────────────────────────────────────────────────────────────────
col_logo, col_title = st.columns([1, 5])
with col_title:
    st.title("📊 Monitora · Mesa de Commodities")
    regime_now = regimes.iloc[-1] if not regimes.empty else False
    badge = "🔴 ALTA VOL" if regime_now else "🟢 VOL NORMAL"
    st.markdown(f"**Banco Alpha Trading** &nbsp;|&nbsp; {badge} &nbsp;|&nbsp; `{len(prices)} dias de dados`")

st.markdown("---")

# ── KPIs da carteira ──────────────────────────────────────────────────────────

def calc_portfolio_value() -> tuple:
    """Retorna (valor_total, pnl_1d, greeks_port) da carteira."""
    total_val   = 0.0
    total_delta = 0.0
    total_vega  = 0.0
    total_theta = 0.0

    for pos in PORTFOLIO:
        tk  = pos['ticker']
        if tk not in spots.index:
            continue
        S   = float(spots[tk])
        T   = pos['maturity_days'] / 365.0
        sig = float(vols.get(tk, 0.25))
        d   = pos['direction']
        qty = pos['quantity']
        csize = pos['contract_size']

        if pos['asset_type'] == 'future':
            # Notional = S * qty * contract_size (aproximação)
            notional = S * qty * csize
            total_val   += d * notional
            total_delta += d * qty * csize * 1.0      # delta futuro = 1
        else:
            K   = S * pos['moneyness']
            res = black_scholes(S, K, T, r, sig, pos['option_type'])
            val = res.price * qty * csize
            total_val   += d * val
            total_delta += d * qty * csize * res.greeks.delta
            total_vega  += d * qty * csize * res.greeks.vega
            total_theta += d * qty * csize * res.greeks.theta

    # P&L do dia anterior (aproximação linear)
    pnl_1d = 0.0
    if len(returns) > 1:
        last_ret = returns.iloc[-1]
        for pos in PORTFOLIO:
            tk = pos['ticker']
            if tk not in last_ret.index:
                continue
            S = float(spots[tk])
            dS = S * float(last_ret[tk])
            if pos['asset_type'] == 'future':
                pnl_1d += pos['direction'] * pos['quantity'] * pos['contract_size'] * dS
            else:
                T  = pos['maturity_days'] / 365.0
                K  = S * pos['moneyness']
                sig= float(vols.get(tk, 0.25))
                d  = black_scholes(S, K, T, r, sig, pos['option_type']).greeks.delta
                pnl_1d += pos['direction'] * pos['quantity'] * pos['contract_size'] * d * dS

    return total_val, pnl_1d, total_delta, total_vega, total_theta


total_val, pnl_1d, port_delta, port_vega, port_theta = calc_portfolio_value()

cols = st.columns(5)
metrics = [
    ("VALOR CARTEIRA (USD)",  f"${total_val/1e6:.2f}M",   None),
    ("P&L DO DIA (USD)",      f"${pnl_1d:+,.0f}",         pnl_1d),
    ("DELTA TOTAL",           f"{port_delta:,.0f}",        None),
    ("VEGA TOTAL (USD/vol%)", f"${port_vega:,.0f}",        port_vega),
    ("THETA (USD/dia)",       f"${port_theta:,.0f}",       port_theta),
]
for col, (label, value, sign) in zip(cols, metrics):
    with col:
        if sign is None:
            color_class = ""
        elif sign >= 0:
            color_class = "metric-delta-pos"
        else:
            color_class = "metric-delta-neg"
        st.markdown(f"""
        <div class="metric-card">
          <div class="metric-label">{label}</div>
          <div class="metric-value">{value}</div>
        </div>""", unsafe_allow_html=True)

st.markdown("---")

# ── Duas colunas principais ────────────────────────────────────────────────────
col_left, col_right = st.columns([3, 2])

with col_left:
    st.markdown('<div class="section-header">Performance dos Ativos (1 ano normalizado)</div>',
                unsafe_allow_html=True)

    norm_prices = prices / prices.iloc[0] * 100
    fig_perf = go.Figure()
    colors = px.colors.qualitative.Vivid
    for i, tk in enumerate(prices.columns):
        fig_perf.add_trace(go.Scatter(
            x=norm_prices.index, y=norm_prices[tk],
            name=TICKER_NAMES.get(tk, tk),
            line=dict(width=1.8, color=colors[i % len(colors)]),
            hovertemplate=f'<b>{TICKER_NAMES.get(tk,tk)}</b><br>%{{x|%d/%m/%Y}}: %{{y:.1f}}<extra></extra>'
        ))

    # Overlay de regime de alta vol
    if regimes.any():
        rv_idx = regimes[regimes].index
        fig_perf.add_vrect(
            x0=rv_idx.min(), x1=rv_idx.max(),
            fillcolor='rgba(239,68,68,0.08)', line_width=0,
            annotation_text="Alta Vol", annotation_position="top left"
        )

    fig_perf.update_layout(
        template='plotly_dark', height=320,
        legend=dict(orientation='h', y=-0.2),
        margin=dict(l=0, r=0, t=10, b=0),
        xaxis_title=None, yaxis_title='Base 100',
    )
    st.plotly_chart(fig_perf, use_container_width=True)

with col_right:
    st.markdown('<div class="section-header">Volatilidade Histórica Anualizada</div>',
                unsafe_allow_html=True)

    vol_df = vols.sort_values(ascending=True).reset_index()
    vol_df.columns = ['Ticker', 'Vol']
    vol_df['Nome'] = vol_df['Ticker'].map(lambda x: TICKER_NAMES.get(x, x))
    vol_df['Cor']  = vol_df['Vol'].apply(
        lambda v: '#ef4444' if v > 0.40 else ('#f59e0b' if v > 0.25 else '#10b981')
    )

    fig_vol = go.Figure(go.Bar(
        x=vol_df['Vol'] * 100,
        y=vol_df['Nome'],
        orientation='h',
        marker_color=vol_df['Cor'],
        text=vol_df['Vol'].apply(lambda v: f'{v:.1%}'),
        textposition='outside',
    ))
    fig_vol.update_layout(
        template='plotly_dark', height=320,
        margin=dict(l=0, r=40, t=10, b=0),
        xaxis_title='Volatilidade (% a.a.)',
        yaxis_title=None,
    )
    st.plotly_chart(fig_vol, use_container_width=True)

# ── Tabela da carteira ────────────────────────────────────────────────────────
st.markdown('<div class="section-header">Posições da Mesa</div>', unsafe_allow_html=True)

table_rows = []
for pos in PORTFOLIO:
    tk  = pos['ticker']
    S   = float(spots.get(tk, np.nan))
    sig = float(vols.get(tk, np.nan))
    dir_label = "Comprado" if pos['direction'] > 0 else "Vendido"

    row = dict(
        Ativo        = pos['name'],
        Instrumento  = pos['instrument'],
        Direção      = dir_label,
        Vencimento   = f"{pos['maturity_days']}d",
        Quantidade   = f"{pos['quantity']:,}",
        Spot         = f"${S:,.2f}" if not np.isnan(S) else "N/A",
        Vol_Hist     = f"{sig:.1%}" if not np.isnan(sig) else "N/A",
    )

    if pos['asset_type'] == 'option' and not np.isnan(S):
        T   = pos['maturity_days'] / 365.0
        K   = S * pos['moneyness']
        res = black_scholes(S, K, T, r, sig, pos['option_type'])
        row['Strike']   = f"${K:.2f}"
        row['Preco_Op'] = f"${res.price:.4f}"
        row['Delta']    = f"{res.greeks.delta:+.3f}"
        row['Vega']     = f"${res.greeks.vega:,.2f}"
    else:
        row['Strike']   = "—"
        row['Preco_Op'] = "—"
        row['Delta']    = "1.000" if pos['direction'] > 0 else "-1.000"
        row['Vega']     = "—"

    table_rows.append(row)

df_cart = pd.DataFrame(table_rows)
st.dataframe(
    df_cart,
    use_container_width=True,
    hide_index=True,
    column_config={
        'Direção': st.column_config.TextColumn(width='small'),
        'Delta':   st.column_config.TextColumn(width='small'),
    }
)

# ── Correlação ────────────────────────────────────────────────────────────────
st.markdown('<div class="section-header">Matriz de Correlação (retornos diários)</div>',
            unsafe_allow_html=True)

corr = returns.corr()
corr.columns = [TICKER_NAMES.get(c, c) for c in corr.columns]
corr.index   = [TICKER_NAMES.get(c, c) for c in corr.index]

fig_corr = px.imshow(
    corr, text_auto='.2f', aspect='auto',
    color_continuous_scale='RdBu_r', zmin=-1, zmax=1,
    template='plotly_dark',
)
fig_corr.update_layout(height=380, margin=dict(l=0, r=0, t=10, b=0))
st.plotly_chart(fig_corr, use_container_width=True)

st.markdown("---")
st.caption("Use o menu lateral para navegar entre as análises.")
