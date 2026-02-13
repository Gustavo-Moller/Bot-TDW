# Performance Runbook (k6 + Lighthouse)

## 1) Preparacao rapida

1. Suba o painel no ambiente alvo (local ou producao).
2. Garanta um usuario autenticado.
3. Copie o cookie de sessao do navegador (DevTools -> Application -> Cookies).
4. Identifique um `guild_id` valido para teste.
5. Rebuild do CSS estatico do painel:

```powershell
cd "C:\Users\gusta\OneDrive\Área de Trabalho\Code\Bot"
.\tools\build_panel_css.ps1
```

Se o PowerShell bloquear script local, rode:

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\build_panel_css.ps1
```

## 2) Benchmark backend com k6 (15 min)

Arquivo: `tools/perf/panel_benchmark.js`

### 2.1 Comando base

```powershell
k6 run `
  -e BASE_URL="https://nectardc.vertraweb.app" `
  -e AUTH_COOKIE="session=<SEU_COOKIE_AQUI>" `
  -e GUILD_ID="1407363296327237702" `
  -e INCLUDE_ACCESS="1" `
  -e START_VUS="2" `
  -e VUS_1="8" `
  -e VUS_2="16" `
  -e VUS_3="2" `
  -e STAGE_1="2m" `
  -e STAGE_2="10m" `
  -e STAGE_3="3m" `
  tools/perf/panel_benchmark.js
```

### 2.2 Saidas que voce deve salvar

1. `http_req_duration` p50/p95/p99.
2. `panel_dashboard_ms` p50/p95.
3. `panel_guild_page_ms` p50/p95.
4. `panel_guild_api_ms` p50/p95.
5. `panel_guild_stats_ms` p50/p95.
6. `panel_access_ms` p50/p95 (se `INCLUDE_ACCESS=1`).
7. `http_req_failed` (taxa de erro).

## 3) Lighthouse frontend (desktop + mobile)

Rode para cada pagina:

1. `/dashboard`
2. `/guild/<guild_id>?tab=overview`
3. `/access`

### 3.1 Desktop

```powershell
npx lighthouse "https://nectardc.vertraweb.app/dashboard" `
  --preset=desktop `
  --output=json `
  --output=html `
  --output-path="./lighthouse-dashboard-desktop"
```

### 3.2 Mobile

```powershell
npx lighthouse "https://nectardc.vertraweb.app/dashboard" `
  --form-factor=mobile `
  --screenEmulation.mobile=true `
  --throttling-method=simulate `
  --output=json `
  --output=html `
  --output-path="./lighthouse-dashboard-mobile"
```

Repita os dois comandos para as 3 paginas.

## 4) Checklist de comparacao (antes x depois)

Preencha esta tabela com os resultados:

| Metrica | Antes | Depois | Delta |
|---|---:|---:|---:|
| k6 `http_req_duration p95` |  |  |  |
| k6 `panel_dashboard_ms p95` |  |  |  |
| k6 `panel_guild_page_ms p95` |  |  |  |
| k6 `panel_guild_api_ms p95` |  |  |  |
| k6 `panel_guild_stats_ms p95` |  |  |  |
| k6 `http_req_failed` |  |  |  |
| Lighthouse Dashboard FCP (desktop) |  |  |  |
| Lighthouse Dashboard LCP (desktop) |  |  |  |
| Lighthouse Dashboard CLS (desktop) |  |  |  |
| Lighthouse Guild FCP (desktop) |  |  |  |
| Lighthouse Guild LCP (desktop) |  |  |  |
| Lighthouse Guild CLS (desktop) |  |  |  |
| Lighthouse Dashboard FCP (mobile) |  |  |  |
| Lighthouse Dashboard LCP (mobile) |  |  |  |
| Lighthouse Dashboard CLS (mobile) |  |  |  |
| Lighthouse Guild FCP (mobile) |  |  |  |
| Lighthouse Guild LCP (mobile) |  |  |  |
| Lighthouse Guild CLS (mobile) |  |  |  |

## 5) Criterio de aprovado

1. `http_req_failed < 2%`
2. `http_req_duration p95 < 1200ms`
3. `panel_guild_page_ms p95 < 1400ms`
4. `CLS` proximo de `0` na carga inicial.
5. Sem flicker visual da sidebar no reload.

## 6) Notas importantes

1. Se `AUTH_COOKIE` expirar, o k6 vai retornar 302/401 e invalidar a medicao.
2. Se o ambiente tiver CDN/cache variavel, rode pelo menos 3 vezes e use mediana.
3. Sempre compare antes/depois no mesmo horario e perfil de carga.
