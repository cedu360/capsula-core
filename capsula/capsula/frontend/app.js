    // O frontend e a API podem estar em origens diferentes (ver CAPSULA_API_BASE no index.html).
    // Você pode setar window.CAPSULA_API_BASE antes do script para apontar para a API.
    const API = window.CAPSULA_API_BASE || location.origin;
    let SESSION_TOKEN = localStorage.getItem('capsula_session_token') || '';

    // ── Sessão segura em memória ──────────────────────────────────────
    // As palavras secretas NÃO ficam guardadas: nem em localStorage, nem no DOM, nem
    // na memória depois de entrar. Delas saem as chaves (chaves.js) e as palavras
    // são esquecidas na hora. Não existe botão para mostrá-las de novo.
    // _SESSION é destruído ao encerrar sessão ou por auto-lock.
    // carteira: a carteira em tríade, que assina. antiga: a carteira de uma árvore
    // só das mesmas palavras, guardada só para trazer o saldo do endereço antigo.
    let _SESSION = { carteira: null, antiga: null };
    const _LOCK_SECONDS = 30 * 60; // 30 minutos
    let _lockSecondsLeft = _LOCK_SECONDS;
    let _lockInterval = null;
    let _activityTimer = null;

    function closePreview() {
      const card = document.getElementById('previewCard');
      if (card) card.style.display = 'none';
      const p = document.getElementById('preview');
      if (p) p.innerHTML = '';
    }

    function authHeaders(extra = {}) {
      const h = { ...extra };
      if (SESSION_TOKEN) h['Authorization'] = 'Bearer ' + SESSION_TOKEN;
      return h;
    }

    // Corpo de uma operação. NÃO leva a seed: quem prova a identidade é a
    // assinatura que postJson/apiFetch acrescentam (ver chaves.js).
    function getBody(extra = {}) {
      return { ...extra };
    }

    // Só para o que ainda roda com a seed no nó: arquivos cifrados e assinatura
    // de documentos. O nó recusa isso pela rede — funciona no seu próprio nó.
    // Desligado: o site não guarda mais as palavras depois de entrar, então não
    // tem o que mandar.
    function getBodyComSeed(extra = {}) {
      throw new Error('Esta função está desligada nesta versão: ela precisava mandar as palavras secretas para o nó.');
    }

    function carteiraAberta() {
      return !!_SESSION.carteira;
    }

    // fetch para a API: assinado quando há carteira aberta.
    function apiFetch(url, init = {}) {
      return _SESSION.carteira
        ? CapsulaChaves.fetchAssinado(_SESSION.carteira, url, init)
        : fetch(url, init);
    }

    function showToast(msg, type) {
      const t = document.getElementById('toast');
      t.textContent = msg;
      t.classList.remove('warn');
      if (type === 'warn') t.classList.add('warn');
      t.classList.add('show');
      clearTimeout(t._toastTimer);
      t._toastTimer = setTimeout(() => { t.classList.remove('show'); t.classList.remove('warn'); }, type === 'warn' ? 3500 : 1600);
    }

    function setErr(msg) {
      const els = [document.getElementById('errGlobal'), document.getElementById('err')].filter(Boolean);
      for (const el of els) {
        if (!msg) {
          el.style.display = 'none';
          el.textContent = '';
        } else {
          el.style.display = 'block';
          el.textContent = msg;
        }
      }
    }

    function friendlyError(e) {
      const msg = String(e?.message || e || '').trim();
      if (!msg) return 'Erro desconhecido.';
      if (msg.includes('Failed to fetch') || msg.includes('NetworkError')) {
        return 'Não foi possível conectar na API. Verifique se o backend está rodando e se a URL da API está correta.';
      }
      if (msg.startsWith('429')) {
        showToast('⏳ Limite atingido. Aguarde antes de tentar novamente.', 'warn');
        const detail = msg.replace(/^429[^\s]*\s*/, '');
        return detail || '⏳ Limite atingido. Aguarde alguns minutos antes de tentar novamente.';
      }
      if (msg.startsWith('402')) {
        const detail = msg.replace(/^402[^\s]*\s*/, '');
        return detail || '💰 Saldo insuficiente. Obtenha créditos CEDUCOIN primeiro.';
      }
      if (msg.startsWith('413')) {
        const detail = msg.replace(/^413[^\s]*\s*/, '');
        return detail || '📦 Arquivo muito grande. Reduza o tamanho e tente novamente.';
      }
      if (/^4\d\d\b/.test(msg)) {
        return 'Requisição inválida: ' + msg;
      }
      if (/^5\d\d\b/.test(msg)) {
        return 'Falha interna da API: ' + msg;
      }
      return msg;
    }

    async function getJson(path) {
      const r = await fetch(API + path, { headers: authHeaders() });
      const ct = r.headers.get('content-type') || '';
      if (!r.ok) {
        let detail = r.status + ' ' + r.statusText;
        try {
          if (ct.includes('application/json')) {
            const j = await r.json();
            detail = j.detail || JSON.stringify(j);
          } else {
            detail = await r.text();
          }
        } catch (e) { }
        throw new Error(detail);
      }
      return r.json();
    }

    // tx (opcional) = { para, valor, token }: o débito que esta operação causa,
    // assinado no navegador. Sem ele, um nó de entrada malicioso poderia
    // escrever outro valor ou outro destino com a sua assinatura (consenso).
    async function postJson(path, body, tx) {
      const r = await apiFetch(API + path, {
        method: 'POST',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify(body),
        tx: tx,
      });
      const ct = r.headers.get('content-type') || '';
      if (!r.ok) {
        let detail = r.status + ' ' + r.statusText;
        try {
          if (ct.includes('application/json')) {
            const j = await r.json();
            detail = j.detail || JSON.stringify(j);
          } else {
            detail = await r.text();
          }
        } catch (e) { }
        throw new Error(detail);
      }
      return r;
    }

    async function checkHealth() {
      const pill = document.getElementById('apiStatus');
      const dot = document.getElementById('apiDot');
      const txt = document.getElementById('apiStatusText');
      try {
        await getJson('/health');
        if (txt) txt.textContent = 'API: online';
        if (dot) { dot.className = 'online'; }
        if (pill) { pill.style.borderColor = 'rgba(16,185,129,0.45)'; }
      } catch {
        if (txt) txt.textContent = 'API: offline';
        if (dot) { dot.className = 'error'; }
        if (pill) { pill.style.borderColor = 'rgba(239,68,68,0.55)'; }
      }
    }

    async function activate() {
      setErr('');

      // Lê as palavras do formulário. Com a sessão já ativa e o formulário vazio,
      // segue com a carteira que já está aberta (as palavras não ficaram guardadas).
      const rawMnemonic = document.getElementById('mnemonic').value.trim();
      const rawPassphrase = document.getElementById('passphrase').value || '';
      const anterior = { carteira: _SESSION.carteira, antiga: _SESSION.antiga };

      if (!rawMnemonic && !_SESSION.carteira)
        throw new Error('Cole as suas palavras secretas.');

      // As chaves nascem AQUI, no navegador. Para o nó vão só a chave pública e
      // a assinatura de cada operação.
      let carteira = _SESSION.carteira;
      if (rawMnemonic) {
        carteira = await CapsulaChaves.abrir(rawMnemonic, rawPassphrase);
        _SESSION.antiga = await CapsulaChaves.abrirComum(rawMnemonic, rawPassphrase);
      }
      _SESSION.carteira = carteira;
      let j;
      try {
        const r = await postJson('/wallet/inspect', {});
        j = await r.json();
      } catch (e) {
        _SESSION.carteira = rawMnemonic ? null : anterior.carteira;
        _SESSION.antiga = rawMnemonic ? null : anterior.antiga;
        throw e;
      }
      if (j.address !== carteira.endereco) {
        _SESSION.carteira = null;
        _SESSION.antiga = null;
        throw new Error('O nó calculou outro endereço para esta seed: ele está com uma versão antiga do Capsula.');
      }

      // ── As palavras saem do formulário e não ficam em lugar nenhum ──
      clearSensitiveUI();               // zera textarea + passphrase + preview
      _showSessionBar();                // troca form pela barra de sessão

      document.getElementById('walletKV').style.display = 'block';
      document.getElementById('fp').textContent = j.fingerprint;
      document.getElementById('addr').textContent = j.address;

      const hPill = document.getElementById('headerWalletPill');
      if (hPill) {
        hPill.style.display = 'flex';
        const hAddr = document.getElementById('headerWalletAddr');
        if (hAddr) hAddr.textContent = j.address.slice(0, 7) + '...' + j.address.slice(-4);
      }

      await loadBalance();
      conferirEnderecoAntigo().catch(() => { });
      refreshUploadQuota(j.address).catch(() => { });

      return j;
    }

    function _showSessionBar() {
      document.getElementById('mnemonicSection').style.display = 'none';
      document.getElementById('sessionBar').style.display = 'block';
      _startLockTimer();
    }

    function _startLockTimer() {
      clearInterval(_lockInterval);
      _lockSecondsLeft = _LOCK_SECONDS;
      _lockInterval = setInterval(() => {
        _lockSecondsLeft--;
        const m = String(Math.floor(_lockSecondsLeft / 60)).padStart(2, '0');
        const s = String(_lockSecondsLeft % 60).padStart(2, '0');
        const el = document.getElementById('sessionLockTimer');
        if (el) el.textContent = `${m}:${s}`;
        const bar = document.getElementById('lockProgressBar');
        if (bar) bar.style.width = ((_lockSecondsLeft / _LOCK_SECONDS) * 100) + '%';
        if (_lockSecondsLeft <= 0) doLockSession();
      }, 1000);
      // Reseta o timer em qualquer atividade do usuário
      ['mousedown', 'keydown', 'touchstart', 'scroll'].forEach(ev => {
        document.removeEventListener(ev, _resetLockTimer);
        document.addEventListener(ev, _resetLockTimer, { passive: true });
      });
    }

    function _resetLockTimer() {
      _lockSecondsLeft = _LOCK_SECONDS;
    }

    function esconderPalavrasNovas() {
      const c = document.getElementById('cxPalavrasNovas');
      if (c) { c.innerHTML = ''; c.style.display = 'none'; }
    }

    function doLockSession() {
      clearInterval(_lockInterval);
      esconderPalavrasNovas();
      esconderEnderecoAntigo();
      _SESSION.carteira = null;
      _SESSION.antiga = null;
      _chatAddress = null;
      if (_chatWs) { try { _chatWs.close(); } catch (_) { } _chatWs = null; }
      // Mostra form de login novamente, esconde barra de sessão e walletKV
      document.getElementById('mnemonicSection').style.display = 'block';
      document.getElementById('sessionBar').style.display = 'none';
      document.getElementById('walletKV').style.display = 'none';
      const hPill = document.getElementById('headerWalletPill');
      if (hPill) hPill.style.display = 'none';
      document.getElementById('fp').textContent = '';
      document.getElementById('addr').textContent = '';
      document.getElementById('balCoin').textContent = '-';
      chatUpdateBadge();
      showToast('Sessão encerrada. Insira sua seed para continuar.', 'warn');
      showTab('wallet');
    }


    async function refreshUploadQuota(address) {
      if (!address) {
        const addrEl = document.getElementById('addr');
        address = addrEl ? addrEl.textContent.trim() : '';
      }
      if (!address) return;
      const quotaEl = document.getElementById('uploadQuota');
      if (!quotaEl) return;
      try {
        const r = await fetch(API + '/antispam/status?address=' + encodeURIComponent(address), { headers: authHeaders() });
        if (!r.ok) return;
        const j = await r.json();
        const up = j.limits && j.limits.upload;
        if (!up) return;
        quotaEl.textContent = `${up.remaining} de ${up.limit} uploads restantes nesta hora`;
      } catch (e) {
        quotaEl.textContent = '';
      }
    }

    async function marketList() {
      const bid = parseInt(document.getElementById('marketBid').value, 10);
      const price = parseFloat(document.getElementById('marketPrice').value || '0');
      const license = document.getElementById('marketLicense').value;
      if (!bid) throw new Error('Informe o número do documento.');
      await postJson('/market/list', getBody({ bid, price, license, currency: 'CEDUCOIN' }));
      showToast('Publicado no mercado!');
      await loadMarketListings();
    }

    async function marketUnlist() {
      const bid = parseInt(document.getElementById('marketBid').value, 10);
      if (!bid) throw new Error('Informe o número do documento.');
      await postJson('/market/unlist', getBody({ bid }));
      showToast('Retirado do mercado.');
      await loadMarketListings();
    }

    // ============================================================
    // SMART CONTRACTS — metadados de templates
    // ============================================================
    // ================= CONTRACT STUDIO =================

    function studioTab(name) {
      document.querySelectorAll('[data-studio-tab]').forEach(el => el.style.display = 'none')
      document.querySelectorAll('[data-studio]').forEach(btn => btn.classList.remove('active'))
      const el = document.querySelector(`[data-studio-tab="${name}"]`)
      if (el) el.style.display = ''
      const btn = document.querySelector(`[data-studio="${name}"]`)
      if (btn) btn.classList.add('active')
      if (name === 'list') loadContracts()
      if (name === 'wasm') loadWasmStatus()
    }

    async function loadWasmStatus() {
      const [vmRes, commRes] = await Promise.allSettled([
        getJson('/execution/status'),
        getJson('/execution/committee/status'),
      ])

      // VM status
      const vmPill = document.getElementById('wasmVmPill')
      const vmDetail = document.getElementById('wasmVmDetail')
      if (vmPill && vmDetail) {
        const vm = vmRes.status === 'fulfilled' ? vmRes.value : null
        if (vm && vm.status !== 'unavailable') {
          vmPill.className = 'wasm-status-pill done'
          vmPill.textContent = '● Ativo'
          vmDetail.textContent = `${vm.wasm_runtime || 'wasmtime'} · ${vm.contracts_deployed ?? 0} contratos deployados`
        } else {
          vmPill.className = 'wasm-status-pill planned'
          vmPill.textContent = '○ wasmtime não instalado'
          vmDetail.textContent = 'Execute: pip3 install wasmtime --break-system-packages'
        }
      }

      // Committee status
      const commPill = document.getElementById('wasmCommitteePill')
      const commDetail = document.getElementById('wasmCommitteeDetail')
      const commMode = document.getElementById('wasmCommitteeMode')
      if (commPill && commDetail) {
        const comm = commRes.status === 'fulfilled' ? commRes.value : null
        if (comm && comm.ok) {
          commPill.className = 'wasm-status-pill building'
          commPill.textContent = '◉ Ativo'
          if (commMode) commMode.textContent = comm.mode || 'central-sequencer'
          commDetail.textContent = `Quorum: ${Math.round((comm.quorum_fraction || 0.67) * 100)}% · Timeout: ${(comm.timeout_ms || 5000) / 1000}s · ${comm.total_proofs_stored ?? 0} provas`
        } else {
          commPill.className = 'wasm-status-pill planned'
          commPill.textContent = '○ Indisponível'
          if (commMode) commMode.textContent = '—'
          commDetail.textContent = 'Execution Layer não iniciada.'
        }
      }
    }

    // ── Textos base dos templates jurídicos ───────────────────────
    const _LEGAL_TEXTS = {
      nda: `ACORDO DE CONFIDENCIALIDADE (NDA)

Celebrado entre:
  Parte A (Disclosing Party): {{ParteA}}
  Parte B (Receiving Party):  {{ParteB}}

CLÁUSULA 1 — OBJETO
As Partes concordam em manter em sigilo todas as informações técnicas, comerciais, financeiras e estratégicas trocadas no âmbito de sua relação, identificadas como confidenciais pela Parte Divulgante.

CLÁUSULA 2 — OBRIGAÇÕES DA PARTE RECEPTORA
A Parte B obriga-se a: (i) não divulgar as informações a terceiros sem autorização prévia e por escrito; (ii) utilizá-las exclusivamente para os fins acordados; (iii) adotar medidas de proteção equivalentes às aplicadas às suas próprias informações confidenciais; (iv) notificar imediatamente a Parte A em caso de vazamento acidental.

CLÁUSULA 3 — PRAZO
O presente acordo vigorará por 2 (dois) anos a partir da data de assinatura, podendo ser renovado por mútuo acordo formalizado em aditivo.

CLÁUSULA 4 — PENALIDADES
O descumprimento de qualquer cláusula sujeita a Parte infratora ao pagamento de multa equivalente a 20% do valor do projeto em vigor, além de indenização integral por perdas, danos e lucros cessantes.

CLÁUSULA 5 — EXCEÇÕES
Não são consideradas confidenciais informações que: (i) já sejam de domínio público; (ii) sejam obtidas de terceiro sem restrição; (iii) sejam exigidas por lei ou ordem judicial.

CLÁUSULA 6 — FORO
Fica eleito o foro da comarca de domicílio da Parte A para dirimir quaisquer controvérsias oriundas deste instrumento, com renúncia a qualquer outro.

Data de criação registrada no ledger Capsula OS.
Assinaturas digitais registradas on-chain.`,

      service: `CONTRATO DE PRESTAÇÃO DE SERVIÇOS

Contratante: {{ParteA}}
Contratado:  {{ParteB}}

CLÁUSULA 1 — OBJETO
O Contratado prestará os seguintes serviços ao Contratante:
[Descreva aqui o escopo detalhado dos serviços contratados]

CLÁUSULA 2 — PRAZO DE EXECUÇÃO
Os serviços serão prestados pelo período de [X] dias/meses, com início em [data de início] e término previsto em [data de término].

CLÁUSULA 3 — REMUNERAÇÃO E FORMA DE PAGAMENTO
O Contratante pagará ao Contratado o valor de R$ [X] / [X] CEDC, conforme o seguinte cronograma:
  - [X]% na assinatura do contrato
  - [X]% na entrega de cada milestone
  - [X]% no aceite final

CLÁUSULA 4 — ENTREGÁVEIS
Os seguintes entregáveis deverão ser apresentados para aceite:
  1. [Entregável 1] — até [data]
  2. [Entregável 2] — até [data]

CLÁUSULA 5 — MULTA POR ATRASO
O atraso injustificado na entrega acarretará multa de 2% ao dia sobre o valor total do contrato, limitada a 20%.

CLÁUSULA 6 — RESCISÃO
Qualquer parte poderá rescindir este contrato mediante aviso prévio de 15 (quinze) dias, devendo remunerar proporcionalmente os serviços já prestados.`,

      data_sale: `CONTRATO DE CESSÃO DE DADOS

Cedente:      {{ParteA}}
Cessionário:  {{ParteB}}

CLÁUSULA 1 — OBJETO
O Cedente cede em caráter definitivo e irrevogável ao Cessionário o conjunto de dados identificado como:
[Identificação do dataset: nome, formato, período, hash de verificação]

CLÁUSULA 2 — PREÇO E PAGAMENTO
O valor da cessão é de R$ [X] / [X] CEDC, a ser pago conforme:
[Descreva condições de pagamento]

CLÁUSULA 3 — LIMITAÇÕES DE USO
Os Dados poderão ser utilizados exclusivamente para [finalidade específica], sendo expressamente vedado:
  (i)  Revenda ou sublicenciamento a terceiros;
  (ii) Uso para treinamento de modelos de IA sem autorização prévia e por escrito;
  (iii) Vinculação a campanhas de marketing direto sem consentimento dos titulares.

CLÁUSULA 4 — GARANTIAS DO CEDENTE
O Cedente declara e garante ser titular legítimo dos Dados, que a cessão não viola direitos de terceiros e que os Dados foram coletados em conformidade com a legislação vigente.

CLÁUSULA 5 — LGPD E PRIVACIDADE
As partes comprometem-se a observar integralmente a Lei Geral de Proteção de Dados Pessoais (Lei nº 13.709/2018) e regulamentações complementares da ANPD.

CLÁUSULA 6 — FORO
Comarca de domicílio do Cedente, com renúncia a qualquer outro.`,

      data_license: `CONTRATO DE LICENÇA DE USO DE DADOS

Licenciante: {{ParteA}}
Licenciado:  {{ParteB}}

CLÁUSULA 1 — LICENÇA CONCEDIDA
O Licenciante concede ao Licenciado licença não-exclusiva, intransferível e revogável para acessar e utilizar os dados identificados como:
[Identificação do dataset: nome, formato, hash de verificação]
para a finalidade exclusiva de: [finalidade autorizada].

CLÁUSULA 2 — PRAZO
A licença vigorará por [X] meses/anos a partir da data de assinatura, podendo ser renovada mediante novo instrumento escrito.

CLÁUSULA 3 — RESTRIÇÕES
É expressamente vedado ao Licenciado:
  (i)  Sublicenciar, vender ou transferir os dados a terceiros;
  (ii) Modificar os dados e redistribuí-los como se fossem originais;
  (iii) Utilizar para fins distintos do expressamente autorizado neste instrumento.

CLÁUSULA 4 — ROYALTIES E PAGAMENTO
O Licenciado pagará ao Licenciante o valor de [R$ X / X CEDC] [mensais/por uso/anuais], registrado automaticamente no ledger Capsula.

CLÁUSULA 5 — RESCISÃO
O descumprimento de qualquer cláusula implica rescisão imediata da licença, sem prejuízo de indenização por danos.`,

      sla: `ACORDO DE NÍVEL DE SERVIÇO (SLA)

Provedor de Serviço: {{ParteA}}
Cliente:             {{ParteB}}

CLÁUSULA 1 — SERVIÇOS COBERTOS
Este SLA aplica-se aos seguintes serviços:
[Descreva os serviços: nome, descrição, escopo]

CLÁUSULA 2 — DISPONIBILIDADE MÍNIMA GARANTIDA
O Provedor garante disponibilidade mínima de [99,5]% para os serviços cobertos, medida mensalmente excluindo janelas de manutenção programadas.

CLÁUSULA 3 — JANELA DE MANUTENÇÃO
Manutenções programadas ocorrerão em: [dia da semana e horário], com aviso prévio de [X] horas ao Cliente.

CLÁUSULA 4 — TEMPO DE RESPOSTA A INCIDENTES
  - Incidente Crítico (serviço indisponível):  resposta em até 2 horas
  - Incidente Alto (degradação severa):        resposta em até 4 horas
  - Incidente Médio (degradação parcial):      resposta em até 8 horas
  - Incidente Baixo (solicitação de melhoria): resposta em até 3 dias úteis

CLÁUSULA 5 — PENALIDADES POR VIOLAÇÃO
  - Disponibilidade < 99,5% e ≥ 99,0%: desconto de 10% na fatura do mês
  - Disponibilidade < 99,0% e ≥ 95,0%: desconto de 25% na fatura do mês
  - Disponibilidade < 95,0%:           desconto de 50% ou direito de rescisão sem multa

CLÁUSULA 6 — MÉTODO DE MEDIÇÃO
A disponibilidade será medida por ferramenta de monitoramento acordada, cujos relatórios serão disponibilizados mensalmente ao Cliente.`,

      royalty: `CONTRATO DE ROYALTIES

Criador/Titular: {{ParteA}}
Distribuidor:    {{ParteB}}

CLÁUSULA 1 — OBJETO
O Criador autoriza o Distribuidor a explorar comercialmente a obra identificada como:
[Nome da obra / produto / propriedade intelectual]
em todos os canais e territórios acordados, em troca de royalties conforme definido neste instrumento.

CLÁUSULA 2 — PERCENTUAL DE ROYALTIES
O Distribuidor pagará ao Criador [X]% sobre a receita bruta auferida pela exploração da obra, registrado on-chain a cada evento de venda ou licenciamento.

CLÁUSULA 3 — FREQUÊNCIA E FORMA DE PAGAMENTO
Pagamentos ocorrerão [mensalmente / a cada evento / trimestralmente], automaticamente registrados no ledger Capsula OS com prova imutável de cada transação.

CLÁUSULA 4 — DIREITO DE AUDITORIA
O Criador terá direito de auditar as receitas a qualquer momento, com acesso ao histórico completo e imutável do ledger, sem necessidade de autorização prévia do Distribuidor.

CLÁUSULA 5 — VIGÊNCIA
O contrato vigorará enquanto a obra estiver sendo comercializada, podendo ser encerrado por qualquer parte com aviso prévio de [30] dias.

CLÁUSULA 6 — PROPRIEDADE INTELECTUAL
Este instrumento não transfere ao Distribuidor qualquer direito de propriedade sobre a obra, sendo a exploração comercial estritamente limitada ao escopo aqui definido.`
    }

    // ── Modo (Jurídico / Programável) ─────────────────────────────
    function selectContractMode(mode) {
      const legalFlow = document.getElementById('legalContractFlow')
      const wasmFlow = document.getElementById('wasmContractFlow')
      const cardLegal = document.getElementById('modeCardLegal')
      const cardWasm = document.getElementById('modeCardWasm')
      if (!legalFlow || !wasmFlow) return
      if (!mode) {
        legalFlow.style.display = 'none'
        wasmFlow.style.display = 'none'
        if (cardLegal) cardLegal.classList.remove('selected')
        if (cardWasm) cardWasm.classList.remove('selected')
        return
      }
      if (mode === 'legal') {
        legalFlow.style.display = ''
        wasmFlow.style.display = 'none'
        if (cardLegal) cardLegal.classList.add('selected')
        if (cardWasm) cardWasm.classList.remove('selected')
        setTimeout(() => legalFlow.scrollIntoView({ behavior: 'smooth', block: 'nearest' }), 80)
      } else {
        legalFlow.style.display = 'none'
        wasmFlow.style.display = ''
        if (cardWasm) cardWasm.classList.add('selected')
        if (cardLegal) cardLegal.classList.remove('selected')
        // reset form
        const formArea = document.getElementById('contractFormArea')
        if (formArea) formArea.style.display = 'none'
        document.querySelectorAll('[data-tpl]').forEach(c => c.classList.remove('selected'))
        setTimeout(() => wasmFlow.scrollIntoView({ behavior: 'smooth', block: 'nearest' }), 80)
      }
    }

    // ── Template jurídico ─────────────────────────────────────────
    function selectLegalTpl(tplId) {
      document.querySelectorAll('[data-legal-tpl]').forEach(c => c.classList.remove('selected'))
      const editorArea = document.getElementById('legalEditorArea')
      if (!tplId) {
        if (editorArea) editorArea.style.display = 'none'
        return
      }
      const card = document.querySelector(`[data-legal-tpl="${tplId}"]`)
      if (card) card.classList.add('selected')
      loadLegalTemplate(tplId)
      // parties
      const partiesArea = document.getElementById('legalPartiesArea')
      if (partiesArea) {
        partiesArea.innerHTML = `
          <div style="min-width:260px;flex:1;"><label>Parte A (endereço público)</label>
            <input id="legalPartyA" placeholder="CAPS0x…" /></div>
          <div style="min-width:260px;flex:1;"><label>Parte B (endereço público)</label>
            <input id="legalPartyB" placeholder="CAPS0x…" /></div>`
      }
      if (editorArea) {
        editorArea.style.display = ''
        setTimeout(() => editorArea.scrollIntoView({ behavior: 'smooth', block: 'nearest' }), 80)
      }
    }

    function loadLegalTemplate(tplId) {
      const el = document.getElementById('legalEditorText')
      if (!el || !tplId) return
      el.value = _LEGAL_TEXTS[tplId] || ''
    }

    function legalObfuscateChanged() {
      const cb = document.getElementById('legalObfuscate')
      const badge = document.getElementById('legalObfCost')
      if (badge) badge.style.display = cb?.checked ? 'inline' : 'none'
    }

    async function createLegalContract() {
      const out = document.getElementById('legalContractOut')
      if (out) out.textContent = '⏳ Registrando…'
      try {
        if (!carteiraAberta()) throw new Error('Ative uma wallet antes.')
        const tplCard = document.querySelector('[data-legal-tpl].selected')
        if (!tplCard) throw new Error('Selecione um modelo jurídico.')
        const tplId = tplCard.dataset.legalTpl
        const title = (document.getElementById('legalTitle')?.value || '').trim()
        if (!title) throw new Error('Informe o título do contrato.')
        const fullText = (document.getElementById('legalEditorText')?.value || '').trim()
        if (!fullText) throw new Error('O corpo do contrato não pode estar vazio.')
        const partyA = (document.getElementById('legalPartyA')?.value || '').trim()
        const partyB = (document.getElementById('legalPartyB')?.value || '').trim()
        if (!partyA || !partyB) throw new Error('Informe os endereços de Parte A e Parte B.')
        const isPublic = !document.getElementById('legalObfuscate')?.checked
        const parentId = (document.getElementById('legalParentId')?.value || '').trim() || null
        const amendReason = (document.getElementById('legalAmendReason')?.value || '').trim() || null

        const payload = {
          template_id: tplId,
          title,
          parties: { parte_a: partyA, parte_b: partyB },
          full_text: fullText,
          public: isPublic,
          parent_contract_id: parentId,
          amendment_reason: amendReason,
        }
        const j = await postJson('/legal_contract/deploy', payload)
        if (!j.ok) throw new Error(j.detail || 'Erro ao registrar contrato.')
        if (out) out.textContent = `✅ Contrato registrado!\nID: ${j.contract_id}\nHash: ${j.text_hash?.slice(0,16)}…\nVersão: v${j.version}`
        showToast('Contrato jurídico registrado no ledger')
        // atualiza lista
        const addr = document.getElementById('contractsAddress')?.value || document.getElementById('addr')?.textContent || ''
        if (addr) loadLegalContracts(addr)
      } catch (e) {
        if (out) out.textContent = '❌ ' + e.message
        showToast(e.message, 'error')
      }
    }

    async function loadLegalContracts(addr) {
      const el = document.getElementById('legalContractsOut')
      if (!el) return
      if (!addr) { el.innerHTML = '<div class="muted" style="font-size:12px;">Informe um endereço.</div>'; return }
      el.innerHTML = '<div class="muted" style="font-size:12px;">Carregando…</div>'
      try {
        const j = await getJson('/legal_contract/by_address?address=' + encodeURIComponent(addr))
        const items = j.contracts || []
        if (!items.length) {
          el.innerHTML = '<div class="empty-state"><span class="empty-icon">📜</span><p>Nenhum contrato jurídico encontrado para este endereço.</p></div>'
          return
        }
        const TPL_LABELS = { nda: 'NDA', service: 'Prestação de Serviço', data_sale: 'Cessão de Dados', data_license: 'Licença de Dados', sla: 'SLA', royalty: 'Royalties' }
        el.innerHTML = items.map(it => {
          const tplLabel = TPL_LABELS[it.template_id] || (it.template_id || '').toUpperCase()
          const partiesHtml = Object.entries(it.parties || {}).map(([k, v]) =>
            `<span class="muted">${k}:</span> <code style="font-size:11px;">${String(v).slice(0,14)}…</code>`
          ).join('&ensp;')
          const pubBadge = it.public
            ? '<span class="pill" style="color:var(--accent2);border-color:rgba(0,229,160,0.3);background:rgba(0,229,160,0.07);font-size:10px;">🌐 Público</span>'
            : '<span class="pill" style="color:#f59e0b;border-color:rgba(245,158,11,0.3);background:rgba(245,158,11,0.07);font-size:10px;">🔒 Ofuscado</span>'
          const amendHtml = it.parent_contract_id
            ? `<div class="muted" style="font-size:11px;margin-top:3px;">Aditivo de: <code>${it.parent_contract_id.slice(0,16)}…</code>${it.amendment_reason ? ' — ' + it.amendment_reason : ''}</div>`
            : ''
          const ts = it.timestamp ? new Date(it.timestamp * 1000).toLocaleDateString('pt-BR') : '—'
          return `<div class="box" style="margin:10px 0;border-left:3px solid rgba(124,58,237,0.5);">
            <div style="display:flex;justify-content:space-between;align-items:start;gap:10px;flex-wrap:wrap;">
              <div>
                <b>${tplLabel}</b> <span class="pill" style="font-size:10px;margin-left:4px;">v${it.version || 1}</span>
                &ensp;<code style="font-size:11px;color:var(--muted);">${(it.contract_id||'').slice(0,16)}…</code>
                ${it.title ? `<div class="muted" style="font-size:12px;margin-top:3px;">"${it.title}"</div>` : ''}
              </div>
              <div style="display:flex;gap:4px;flex-wrap:wrap;">${pubBadge}</div>
            </div>
            <div class="muted" style="margin-top:5px;font-size:11px;">${partiesHtml}</div>
            ${amendHtml}
            <div class="muted" style="font-size:11px;margin-top:3px;">Hash: <code>${(it.text_hash||'').slice(0,16)}…</code> &middot; ${ts}</div>
            <div style="display:flex;gap:6px;margin-top:10px;flex-wrap:wrap;">
              <button class="btn-ghost btn-mini" onclick='viewLegalContract("${it.contract_id}")'>Ver contrato</button>
              <button class="btn-ghost btn-mini" onclick='amendLegalContract("${it.contract_id}","${it.template_id}")'>Criar Aditivo</button>
            </div>
            <div id="legal-detail-${(it.contract_id||'').slice(-8)}" style="display:none;margin-top:10px;"></div>
          </div>`
        }).join('')
      } catch (e) {
        el.innerHTML = '<div class="muted" style="font-size:12px;">Erro ao carregar contratos jurídicos.</div>'
      }
    }

    async function viewLegalContract(contractId) {
      const shortId = contractId.slice(-8)
      const el = document.getElementById(`legal-detail-${shortId}`)
      if (!el) return
      if (el.style.display !== 'none') { el.style.display = 'none'; return }
      el.innerHTML = '<div class="muted" style="font-size:12px;">Carregando…</div>'
      el.style.display = ''
      try {
        const j = await getJson('/legal_contract/' + encodeURIComponent(contractId))
        let html = ''
        if (j.full_text) {
          html += `<pre style="font-size:11px;white-space:pre-wrap;word-break:break-word;background:rgba(0,0,0,0.2);padding:12px;border-radius:8px;max-height:400px;overflow-y:auto;line-height:1.6;">${j.full_text.replace(/</g,'&lt;')}</pre>`
        } else {
          html += '<div class="muted" style="font-size:12px;">🔒 Texto ofuscado — visível somente às partes.</div>'
        }
        if (j.amendment_chain?.length) {
          html += '<div class="version-chain" style="margin-top:8px;">'
          html += '<span class="muted" style="font-size:11px;">Aditivos:</span>'
          j.amendment_chain.forEach(a => {
            html += `<span class="version-chip" onclick='scanTab("search");document.getElementById("scanSearchInput").value="${a.contract_id}";doScanSearch()'>v${a.version} ${a.amendment_reason ? '('+a.amendment_reason+')' : ''}</span>`
          })
          html += '</div>'
        }
        el.innerHTML = html
      } catch (e) {
        el.innerHTML = '<div class="muted" style="font-size:12px;">Erro ao carregar contrato.</div>'
      }
    }

    function amendLegalContract(parentId, tplId) {
      // vai para a sub-aba Criar, modo Jurídico, e pré-preenche o campo de aditivo
      studioTab('create')
      selectContractMode('legal')
      if (tplId) selectLegalTpl(tplId)
      setTimeout(() => {
        const parentEl = document.getElementById('legalParentId')
        if (parentEl) parentEl.value = parentId
        // abre o details
        const details = document.querySelector('#legalEditorArea details')
        if (details) details.open = true
      }, 200)
    }

    function _renderLegalContractResult(j, raw) {
      if (!j || !j.ok) return `<div class="muted" style="font-size:12px;">Contrato jurídico <code>${raw}</code> não encontrado.</div>`
      const TPL_LABELS = { nda: 'NDA', service: 'Prestação de Serviço', data_sale: 'Cessão de Dados', data_license: 'Licença de Dados', sla: 'SLA', royalty: 'Royalties' }
      const tplLabel = TPL_LABELS[j.template_id] || (j.template_id || '').toUpperCase()
      const ts = j.timestamp ? new Date(j.timestamp * 1000).toLocaleString('pt-BR') : '—'
      const partiesHtml = Object.entries(j.parties || {}).map(([k, v]) =>
        `<div><span class="muted" style="font-size:11px;">${k}:</span> <code>${v}</code></div>`
      ).join('')
      let versionChain = ''
      if (j.amendment_chain?.length) {
        versionChain = '<div class="version-chain" style="margin-top:10px;">'
        versionChain += `<span class="version-chip current">v${j.version || 1} (este)</span>`
        j.amendment_chain.forEach(a => {
          versionChain += `<span class="version-chip" onclick='document.getElementById("scanSearchInput").value="${a.contract_id}";doScanSearch()'>v${a.version}</span>`
        })
        versionChain += '</div>'
      }
      let bodyHtml = ''
      if (j.full_text) {
        bodyHtml = `<div class="scan-section"><h4>📄 Texto do Contrato</h4>
          <pre style="font-size:11px;white-space:pre-wrap;word-break:break-word;background:rgba(0,0,0,0.2);padding:14px;border-radius:8px;max-height:500px;overflow-y:auto;line-height:1.65;">${j.full_text.replace(/</g,'&lt;')}</pre>
        </div>`
      } else {
        bodyHtml = '<div class="muted" style="padding:10px 0;">🔒 Texto ofuscado — visível somente às partes signatárias.</div>'
      }
      return `<div class="box">
        <div style="display:flex;justify-content:space-between;align-items:start;gap:10px;flex-wrap:wrap;">
          <div>
            <div class="card-title" style="font-size:14px;">📜 ${tplLabel} — v${j.version || 1}</div>
            <div class="muted" style="font-size:12px;margin-top:2px;">${j.title || ''}</div>
          </div>
          ${j.public ? '<span class="pill" style="color:var(--accent2);font-size:10px;">🌐 Público</span>' : '<span class="pill" style="color:#f59e0b;font-size:10px;">🔒 Ofuscado</span>'}
        </div>
        <div style="margin-top:10px;display:grid;gap:4px;">${partiesHtml}</div>
        <div class="muted" style="margin-top:8px;font-size:11px;">
          ID: <code>${j.contract_id}</code><br>
          Hash SHA-256: <code>${j.text_hash}</code><br>
          Criado em: ${ts}
          ${j.parent_contract_id ? '<br>Aditivo de: <code>' + j.parent_contract_id + '</code>' : ''}
        </div>
        ${versionChain}
        ${bodyHtml}
      </div>`
    }

    function selectContractTpl(tplId) {
      document.querySelectorAll('.contract-tpl-card').forEach(c => c.classList.remove('selected'))
      const formArea = document.getElementById('contractFormArea')
      if (!tplId) {
        if (formArea) formArea.style.display = 'none'
        return
      }
      const card = document.querySelector(`.contract-tpl-card[data-tpl="${tplId}"]`)
      if (card) card.classList.add('selected')
      const sel = document.getElementById('contractTemplate')
      if (sel) sel.value = tplId
      contractTemplateChanged()
      if (formArea) formArea.style.display = ''
      // scroll suave ao form
      setTimeout(() => formArea?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }), 80)
    }

    const _CTM = {
      nda: { parties: [{ k: 'party_a', l: 'Parte A' }, { k: 'party_b', l: 'Parte B' }], params: [] },
      service: { parties: [{ k: 'client', l: 'Contratante (client)' }, { k: 'provider', l: 'Prestador (provider)' }], params: [{ k: 'amount', l: 'Valor (CEDUCOIN)', t: 'number' }] },
      data_sale: { parties: [{ k: 'seller', l: 'Vendedor (seller)' }, { k: 'buyer', l: 'Comprador (buyer)' }], params: [{ k: 'amount', l: 'Valor (CEDUCOIN)', t: 'number' }, { k: 'bid', l: 'BID do arquivo (opcional)', t: 'text' }] },
      data_license: { parties: [{ k: 'licensor', l: 'Licenciante (licensor)' }, { k: 'licensee', l: 'Licenciado (licensee)' }], params: [{ k: 'amount', l: 'Valor (CEDUCOIN)', t: 'number' }, { k: 'bid', l: 'BID do arquivo (opcional)', t: 'text' }, { k: 'expiry_ts', l: 'Vencimento (data)', t: 'date' }] },
      sla: { parties: [{ k: 'client', l: 'Contratante (client)' }, { k: 'provider', l: 'Prestador (provider)' }], params: [{ k: 'amount', l: 'Valor (CEDUCOIN)', t: 'number' }, { k: 'sla_uptime_percent', l: 'Uptime mínimo (%)', t: 'number' }, { k: 'sla_penalty_percent', l: 'Penalidade por falha (% do valor)', t: 'number' }] },
      royalty: { parties: [{ k: 'creator', l: 'Criador (creator)' }, { k: 'distributor', l: 'Distribuidor (distributor)' }], params: [{ k: 'royalty_percent', l: 'Percentual de royalty (%)', t: 'number' }] },
    };

    function contractTemplateChanged() {
      const tpl = document.getElementById('contractTemplate').value;
      const m = _CTM[tpl] || { parties: [], params: [] };
      document.getElementById('contractPartiesArea').innerHTML = m.parties.map(p =>
        `<div style="min-width:280px;flex:1;"><label>${p.l}</label><input id="cp_${p.k}" placeholder="CAPS…" /></div>`
      ).join('');
      document.getElementById('contractParamsArea').innerHTML = m.params.map(p =>
        `<div style="min-width:180px;"><label>${p.l}</label><input id="cpx_${p.k}" type="${p.t || 'text'}" placeholder="${p.t === 'number' ? '0' : ''}" /></div>`
      ).join('');
    }

    async function createContract() {
      if (!carteiraAberta()) throw new Error('Ative uma wallet antes.');
      const tpl = document.getElementById('contractTemplate').value;
      const title = (document.getElementById('contractTitle').value || '').trim();
      if (!title) throw new Error('Informe o título do contrato.');
      const m = _CTM[tpl];
      if (!m) throw new Error('Modelo inválido.');

      const parties = {};
      for (const p of m.parties) {
        const v = (document.getElementById(`cp_${p.k}`)?.value || '').trim();
        if (!v) throw new Error(`Informe o endereço para "${p.l}".`);
        parties[p.k] = v;
      }
      const params = { title };
      for (const p of m.params) {
        const el = document.getElementById(`cpx_${p.k}`);
        const v = (el?.value || '').trim();
        if (!v) continue;
        if (p.t === 'number') params[p.k] = parseFloat(v);
        else if (p.t === 'date') { params[p.k] = new Date(v).getTime() / 1000; }
        else params[p.k] = v;
      }

      const j = await postJson('/contract/create', { template_id: tpl, parties, params });
      if (!j.contract_id) throw new Error(j.detail || 'Erro ao criar contrato.');
      document.getElementById('contractOut').textContent = `✅ Contrato criado!\nID: ${j.contract_id}\nStatus: ${j.state?.status || '-'}${j.escrow_address ? '\nEscrow: ' + j.escrow_address : ''}`;
      showToast('Contrato criado');
      await loadContracts();
    }

    function openNewAcctModal() {
      document.getElementById('newAcctModal').style.display = 'block';
    }

    function closeNewAcctModal() {
      const m = document.getElementById('newAcctModal');
      if (m) m.style.display = 'none';
    }

    // Rede de segurança: nenhum modal pode prender o usuário na tela.
    // Clicar no fundo escuro ou apertar Esc sempre fecha.
    (function habilitarSaidaDosModais() {
      const MODAIS = ['newAcctModal', 'icpModal'];
      const fechar = (el) => { if (el) el.style.display = 'none' };

      document.addEventListener('click', (ev) => {
        // só quando o clique é no próprio overlay, não no cartão de dentro
        if (ev.target && MODAIS.includes(ev.target.id)) fechar(ev.target);
      });

      document.addEventListener('keydown', (ev) => {
        if (ev.key !== 'Escape') return;
        MODAIS.forEach((id) => {
          const el = document.getElementById(id);
          if (el && el.style.display !== 'none') fechar(el);
        });
      });
    })();

    async function newWalletCommon() {
      // fecha o modal ANTES: a carteira e as 12 palavras aparecem atrás dele
      closeNewAcctModal();
      try {
        await newWallet();
      } catch (e) {
        setErr(friendlyError(e));
      }
    }

    async function newWalletLegal() {
      closeNewAcctModal();
      try {
        await newWallet();
      } catch (e) {
        setErr(friendlyError(e));
        return;
      }
      // dica: foco na seção ICP
      try { document.getElementById('legalLabel')?.focus(); } catch { }
      showToast('Conta criada. Agora registre o ICP (A1) na seção Conta jurídica.');
    }

    function openIcpModal(contractId, role) {
      document.getElementById('icpContractId').value = contractId;
      document.getElementById('icpRole').value = role;
      document.getElementById('icpOut').textContent = '';
      document.getElementById('icpModal').style.display = 'block';
    }

    async function icpSignNow() {
      if (!carteiraAberta()) throw new Error('Ative uma wallet antes.');
      const cid = document.getElementById('icpContractId').value;
      const role = document.getElementById('icpRole').value;
      const pfxEl = document.getElementById('icpPfx');
      const pass = document.getElementById('icpPfxPass').value || '';
      if (!pfxEl.files || !pfxEl.files[0]) throw new Error('Selecione um .pfx');

      const fd = new FormData();
      fd.append('contract_id', cid);
      fd.append('role', role);
      fd.append('pfx_password', pass);
      fd.append('pfx', pfxEl.files[0]);

      const r = await apiFetch(API + '/contract/sign-icp', { method: 'POST', headers: authHeaders(), body: fd });
      const j = await r.json();
      if (!r.ok) throw new Error(j.detail || JSON.stringify(j));
      document.getElementById('icpOut').textContent = JSON.stringify(j, null, 2);
      showToast('Assinatura ICP registrada');
    }

    async function legalRegisterIcp() {
      if (!carteiraAberta()) throw new Error('Ative uma wallet antes.');
      const pfxEl = document.getElementById('legalPfx');
      const pass = document.getElementById('legalPfxPass').value || '';
      const label = (document.getElementById('legalLabel').value || '').trim();
      if (!pfxEl.files || !pfxEl.files[0]) throw new Error('Selecione um .pfx');

      const fd = new FormData();
      fd.append('label', label);
      fd.append('pfx_password', pass);
      fd.append('pfx', pfxEl.files[0]);

      const r = await apiFetch(API + '/legal/identity/register', { method: 'POST', headers: authHeaders(), body: fd });
      const j = await r.json();
      if (!r.ok) throw new Error(j.detail || JSON.stringify(j));
      document.getElementById('legalIdOut').textContent = j.legal_identity_id || '-';
      showToast('Identidade jurídica registrada');
    }

    // Renderiza botões de ação contextuais por (template, status)
    function renderContractActions(cid, tpl, status) {
      const btns = [];
      const terminal = ['completed', 'cancelled', 'refunded', 'failed', 'expired'].includes(status);
      const SIGN_ROLES = { nda: ['party_a', 'party_b'], service: ['client', 'provider'], data_sale: ['seller', 'buyer'], data_license: ['licensor', 'licensee'], sla: ['client', 'provider'], royalty: ['creator', 'distributor'] };

      btns.push(`<button class="btn-mini" data-contract-act="audit">📋 Auditoria</button>`);
      btns.push(`<button class="btn-mini" data-contract-act="state">↻ Atualizar</button>`);
      if (terminal) return btns.join('');

      if (status === 'awaiting_signatures') {
        for (const r of (SIGN_ROLES[tpl] || [])) {
          btns.push(`<button class="btn-mini" data-contract-act="sign" data-role="${r}">✍ Assinar (${r})</button>`);
          btns.push(`<button class="btn-mini" data-contract-act="icp" data-role="${r}">🏛 ICP (${r})</button>`);
        }
      }
      if (status === 'awaiting_funds' && ['service', 'data_sale', 'data_license', 'sla'].includes(tpl))
        btns.push(`<button class="btn-mini btn-primary" data-contract-act="deposit">💰 Depositar Escrow</button>`);
      if (status === 'awaiting_access_grant')
        btns.push(`<button class="btn-mini btn-primary" data-contract-act="grant_access">🔑 Conceder Acesso</button>`);
      if (status === 'awaiting_confirmation' && tpl === 'data_sale')
        btns.push(`<button class="btn-mini btn-primary" data-contract-act="confirm_delivery">✅ Confirmar Recebimento</button>`);
      if (status === 'active') {
        if (tpl === 'service' || tpl === 'sla') {
          btns.push(`<button class="btn-mini" data-contract-act="accept">✅ Aceitar Entrega</button>`);
          btns.push(`<button class="btn-mini" data-contract-act="milestone_submit">📤 Enviar Milestone</button>`);
        }
        if (tpl === 'sla')
          btns.push(`<button class="btn-mini" style="color:var(--danger)" data-contract-act="sla_breach">⚠ Violação SLA</button>`);
        if (tpl === 'royalty')
          btns.push(`<button class="btn-mini btn-primary" data-contract-act="royalty_distribute">💸 Distribuir Royalties</button>`);
        if (tpl !== 'royalty')
          btns.push(`<button class="btn-mini" style="color:var(--danger)" data-contract-act="dispute">⚖ Abrir Disputa</button>`);
        btns.push(`<button class="btn-mini" data-contract-act="cancel">✕ Cancelar</button>`);
      }
      if (status === 'milestone_pending') {
        btns.push(`<button class="btn-mini btn-primary" data-contract-act="milestone_approve">✅ Aprovar Milestone</button>`);
        btns.push(`<button class="btn-mini" data-contract-act="milestone_reject">✕ Rejeitar Milestone</button>`);
      }
      if (status === 'disputed')
        btns.push(`<button class="btn-mini" data-contract-act="arbitrate">⚖ Arbitrar</button>`);
      return btns.join('');
    }

    async function contractAction(kind, box, extra) {
      if (!carteiraAberta()) throw new Error('Ative uma wallet antes.');
      const cid = box.getAttribute('data-cid');
      const tpl = box.getAttribute('data-tpl');
      let status = box.getAttribute('data-status') || '';
      const msgEl = box.querySelector('[data-contract-msg]');
      const setMsg = (t, ok = true) => { if (msgEl) { msgEl.textContent = t || ''; msgEl.style.color = ok ? '' : 'var(--danger)'; } };
      const auth = {};   // a identidade vai na assinatura

      const _refreshBox = (newStatus) => {
        if (newStatus && newStatus !== status) {
          status = newStatus;
          box.setAttribute('data-status', newStatus);
          const actEl = box.querySelector('.contract-actions');
          if (actEl) actEl.innerHTML = renderContractActions(cid, tpl, newStatus);
          const pill = box.querySelector('.contract-pill');
          if (pill) {
            const STATUS_LABELS = { awaiting_signatures: 'Aguardando assinaturas', awaiting_funds: 'Aguardando depósito', awaiting_access_grant: 'Aguardando concessão', awaiting_confirmation: 'Aguardando confirmação', active: 'Ativo', milestone_pending: 'Milestone pendente', executing: 'Executando', disputed: 'Em disputa', completed: 'Concluído ✓', cancelled: 'Cancelado', expired: 'Expirado', refunded: 'Reembolsado', failed: 'Falha' };
            const STATUS_COLORS = { active: 'var(--accent2)', completed: 'var(--accent2)', awaiting_signatures: '#f59e0b', awaiting_funds: '#f59e0b', awaiting_access_grant: '#f59e0b', awaiting_confirmation: '#f59e0b', milestone_pending: '#f59e0b', executing: 'var(--accent)', disputed: 'var(--danger)', failed: 'var(--danger)', cancelled: 'var(--muted)', expired: 'var(--muted)', refunded: '#60a5fa' };
            const c = STATUS_COLORS[newStatus] || 'var(--muted)';
            pill.textContent = STATUS_LABELS[newStatus] || newStatus;
            pill.style.color = c; pill.style.borderColor = c + '44'; pill.style.background = c + '11';
          }
        }
      };

      if (kind === 'state') {
        const j = await getJson('/contract/state?contract_id=' + encodeURIComponent(cid));
        const st = j.state || {};
        _refreshBox(st.status);
        const signed = Array.isArray(st.signed_roles) ? st.signed_roles.join(', ') : '-';
        setMsg(`status=${st.status || '-'} · fundos=${st.funds_locked ?? 0} CEDC · assinaram: ${signed || 'nenhum'}`);
        return;
      }
      if (kind === 'sign') {
        const role = extra?.role || '';
        const j = await postJson('/contract/sign', { ...auth, contract_id: cid, role });
        _refreshBox(j.state?.status);
        setMsg('Assinado como ' + role + '. Status: ' + (j.state?.status || '-'));
        return;
      }
      if (kind === 'icp') { openIcpModal(cid, extra?.role || ''); return; }
      if (kind === 'deposit') {
        const amt = parseInt(prompt('Valor a depositar em escrow (CEDUCOIN):', '100') || '0', 10);
        if (!amt || amt <= 0) throw new Error('Valor inválido.');
        // o depósito vai para o escrow do contrato: mesmo endereço que o nó
        // calcula (services/contract_engine.escrow_address_for)
        const esc = 'ESCROW_' + (await CapsulaChaves.sha256Hex(new TextEncoder().encode(String(cid)))).slice(0, 16);
        const j = await postJson('/contract/deposit', { ...auth, contract_id: cid, amount: amt },
          { para: esc, valor: CapsulaChaves.paraMicro(amt), token: 'CEDUCOIN' });
        _refreshBox(j.state?.status);
        setMsg(`Depositados ${amt} CEDC em escrow. Status: ${j.state?.status || '-'}`);
        return;
      }
      if (kind === 'accept') {
        if (!confirm('Confirmar aceite de entrega? O pagamento em escrow será liberado.')) return;
        const j = await postJson('/contract/accept', { ...auth, contract_id: cid });
        _refreshBox(j.state?.status);
        setMsg('Entrega aceita. Status: ' + (j.state?.status || '-'));
        return;
      }
      if (kind === 'grant_access') {
        const token = prompt('Token de acesso (opcional — URL, hash ou chave):', '') || '';
        const j = await postJson('/contract/grant-access', { ...auth, contract_id: cid, access_token: token });
        _refreshBox(j.state?.status);
        setMsg('Acesso concedido. Status: ' + (j.state?.status || '-'));
        return;
      }
      if (kind === 'confirm_delivery') {
        if (!confirm('Confirmar recebimento? O pagamento será liberado ao vendedor.')) return;
        const j = await postJson('/contract/confirm-delivery', { ...auth, contract_id: cid });
        _refreshBox(j.state?.status);
        setMsg('Recebimento confirmado. Status: ' + (j.state?.status || '-'));
        return;
      }
      if (kind === 'dispute') {
        const reason = prompt('Motivo da disputa:', '');
        if (!reason) throw new Error('Informe o motivo da disputa.');
        const arbitrator = prompt('Endereço do árbitro (opcional):', '') || undefined;
        const j = await postJson('/contract/dispute', { ...auth, contract_id: cid, reason, arbitrator });
        _refreshBox(j.state?.status);
        setMsg('Disputa aberta. Status: ' + (j.state?.status || '-'), false);
        return;
      }
      if (kind === 'arbitrate') {
        const dec = confirm('OK = liberar pagamento ao prestador\nCancelar = reembolsar o contratante') ? 'release' : 'refund';
        const reason = prompt('Justificativa:', '') || '';
        const j = await postJson('/contract/arbitrate', { ...auth, contract_id: cid, decision: dec, reason });
        _refreshBox(j.state?.status);
        setMsg(`Decisão: ${dec}. Status: ${j.state?.status || '-'}`);
        return;
      }
      if (kind === 'cancel') {
        const reason = prompt('Motivo do cancelamento:', 'Cancelamento mútuo') || '';
        if (!confirm('Cancelar contrato? Os fundos em escrow serão devolvidos.')) return;
        const j = await postJson('/contract/cancel', { ...auth, contract_id: cid, reason });
        _refreshBox(j.state?.status);
        setMsg('Contrato cancelado. Status: ' + (j.state?.status || '-'));
        return;
      }
      if (kind === 'milestone_submit') {
        const desc = prompt('Descrição do milestone entregue:', '');
        if (!desc) throw new Error('Informe a descrição do milestone.');
        const amt = parseInt(prompt('Valor deste milestone (CEDUCOIN):', '0') || '0', 10);
        const mid = 'MS-' + Date.now();
        const j = await postJson('/contract/milestone', { ...auth, contract_id: cid, milestone_id: mid, description: desc, amount: amt });
        _refreshBox(j.state?.status);
        setMsg('Milestone enviado para aprovação. Status: ' + (j.state?.status || '-'));
        return;
      }
      if (kind === 'milestone_approve') {
        const st_j = await getJson('/contract/state?contract_id=' + encodeURIComponent(cid));
        const pending = (st_j.state?.milestones || []).filter(m => m.status === 'pending');
        if (!pending.length) throw new Error('Nenhum milestone pendente.');
        const ms = pending[0];
        const amt = parseInt(prompt(`Aprovar "${ms.description || 'milestone'}" — valor a liberar (CEDUCOIN):`, String(ms.amount || 0)) || '0', 10);
        if (!confirm(`Liberar ${amt} CEDC para o prestador?`)) return;
        const j = await postJson('/contract/milestone/approve', { ...auth, contract_id: cid, milestone_id: ms.milestone_id, approved_amount: amt });
        _refreshBox(j.state?.status);
        setMsg(`Milestone aprovado · ${amt} CEDC liberados. Status: ${j.state?.status || '-'}`);
        return;
      }
      if (kind === 'milestone_reject') {
        const st_j = await getJson('/contract/state?contract_id=' + encodeURIComponent(cid));
        const pending = (st_j.state?.milestones || []).filter(m => m.status === 'pending');
        if (!pending.length) throw new Error('Nenhum milestone pendente.');
        const ms = pending[0];
        const reason = prompt(`Motivo da rejeição de "${ms.description || 'milestone'}":`, '') || '';
        const j = await postJson('/contract/milestone/reject', { ...auth, contract_id: cid, milestone_id: ms.milestone_id, reason });
        _refreshBox(j.state?.status);
        setMsg('Milestone rejeitado. Prestador pode reenviar. Status: ' + (j.state?.status || '-'));
        return;
      }
      if (kind === 'royalty_distribute') {
        const amt = parseInt(prompt('Valor de royalties a distribuir (CEDUCOIN):', '0') || '0', 10);
        if (!amt || amt <= 0) throw new Error('Valor inválido.');
        const j = await postJson('/contract/royalty/distribute', { ...auth, contract_id: cid, amount: amt });
        setMsg(`${amt} CEDC distribuídos · Total acumulado: ${j.royalties_total || 0} CEDC`);
        return;
      }
      if (kind === 'sla_breach') {
        const desc = prompt('Descrição da violação de SLA:', '');
        if (!desc) throw new Error('Descreva a violação.');
        const penalty = parseInt(prompt('Penalidade (CEDUCOIN) — 0 = calcular automaticamente:', '0') || '0', 10);
        if (!confirm('Registrar violação? Isso encerrará o contrato como FALHA.')) return;
        const j = await postJson('/contract/sla/breach', { ...auth, contract_id: cid, description: desc, penalty_amount: penalty });
        _refreshBox(j.state?.status);
        setMsg(`Violação SLA registrada · penalidade ${j.penalty_applied} CEDC · Status: ${j.state?.status || '-'}`, false);
        return;
      }
      if (kind === 'audit') {
        const j = await getJson('/contract/audit?contract_id=' + encodeURIComponent(cid));
        showContractAuditModal(j);
        return;
      }
    }

    function showContractAuditModal(data) {
      const st = data.state || {};
      const events = data.events || [];
      const EVT = { CONTRACT_CREATED: '📝 Contrato criado', CONTRACT_SIGNED: '✍ Assinado', ICP_SIGNATURE_REGISTERED: '🏛 Assinatura ICP', TOKEN_TRANSFER: '💸 Transferência', FUNDS_LOCKED: '🔒 Fundos bloqueados', ACCESS_GRANTED: '🔑 Acesso concedido', LICENSE_GRANTED: '🔑 Licença concedida', DELIVERY_CONFIRMED: '✅ Entrega confirmada', MILESTONE_SUBMITTED: '📤 Milestone enviado', MILESTONE_APPROVED: '✅ Milestone aprovado', MILESTONE_REJECTED: '✕ Milestone rejeitado', ROYALTY_DISTRIBUTED: '💸 Royalties distribuídos', SLA_BREACH_RECORDED: '⚠ Violação SLA', CONTRACT_DISPUTE_FILED: '⚖ Disputa aberta', CONTRACT_ARBITRATED: '⚖ Arbitrado', CONTRACT_CANCELLED: '✕ Cancelado', REFUND_ISSUED: '↩ Reembolsado', CONTRACT_FAILED: '✕ Falhou', CONTRACT_COMPLETED: '✅ Concluído', DELIVERABLE_ACCEPTED: '✅ Entrega aceita' };
      const ts2s = (ts) => ts ? new Date(ts * 1000).toLocaleString('pt-BR') : '-';

      let html = `<div class="kvs" style="margin-bottom:18px;">
        <div class="k">ID</div><div><code style="font-size:11px;word-break:break-all">${st.contract_id || '-'}</code></div><div></div>
        <div class="k">Modelo</div><div><b>${st.template_id || '-'}</b></div><div></div>
        <div class="k">Status</div><div><b>${st.status || '-'}</b></div><div></div>
        <div class="k">Fundos em escrow</div><div>${st.funds_locked || 0} CEDC</div><div></div>
        ${st.royalties_distributed ? `<div class="k">Royalties distribuídos</div><div>${st.royalties_distributed} CEDC</div><div></div>` : ''}
        <div class="k">Partes</div><div>${Object.entries(st.parties || {}).map(([k, v]) => `<span class="muted">${k}:</span> <code style="font-size:11px">${v}</code>`).join('<br>')}</div><div></div>
        ${(st.signed_roles || []).length ? `<div class="k">Assinaram</div><div>${st.signed_roles.join(', ')}</div><div></div>` : ''}
      </div>
      <div style="font-weight:600;margin-bottom:10px;">Linha do tempo — ${events.length} evento${events.length !== 1 ? 's' : ''}</div>
      <div style="border-left:2px solid var(--border);padding-left:14px;">`;

      for (const ev of events) {
        const label = EVT[ev.type] || ev.type;
        const meta = ev.meta || {};
        let detail = '';
        if (ev.type === 'TOKEN_TRANSFER') detail = `${meta.amount || ''} CEDC · ${(meta.from || '').slice(0, 12)}… → ${(meta.to || '').slice(0, 12)}…`;
        else if (ev.type === 'CONTRACT_SIGNED') detail = `papel: ${meta.role || '-'}`;
        else if (ev.type === 'MILESTONE_SUBMITTED') detail = `"${meta.description || ''}" · ${meta.amount || 0} CEDC`;
        else if (ev.type === 'MILESTONE_APPROVED') detail = `${meta.amount || 0} CEDC aprovados`;
        else if (ev.type === 'ROYALTY_DISTRIBUTED') detail = `${meta.amount || 0} CEDC → ${(meta.to || '').slice(0, 12)}…`;
        else if (ev.type === 'CONTRACT_ARBITRATED') detail = `Decisão: ${meta.decision || '-'}`;
        else if (ev.type === 'CONTRACT_DISPUTE_FILED') detail = `"${meta.reason || ''}"`;
        else if (ev.type === 'SLA_BREACH_RECORDED') detail = `"${meta.description || ''}" · penalidade: ${meta.penalty_amount || 0} CEDC`;
        const pend = !ev.confirmed ? `<span class="pill" style="font-size:9px;color:#f59e0b;border-color:#f59e0b44;background:#f59e0b11">pending</span>` : '';
        html += `<div style="margin-bottom:12px;position:relative;">
          <div style="position:absolute;left:-18px;top:5px;width:7px;height:7px;border-radius:50%;background:var(--accent);"></div>
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">${label} ${pend} <span class="muted" style="font-size:11px;">${ts2s(ev.timestamp)}</span></div>
          ${detail ? `<div class="muted" style="font-size:11px;margin-top:2px;">${detail}</div>` : ''}
        </div>`;
      }
      html += '</div>';

      if ((st.milestones || []).length) {
        html += `<div style="margin-top:20px;font-weight:600;margin-bottom:8px;">Milestones</div>`;
        for (const m of st.milestones) {
          const c = m.status === 'approved' ? 'var(--accent2)' : m.status === 'rejected' ? 'var(--danger)' : '#f59e0b';
          html += `<div class="box" style="margin:6px 0;border-left:3px solid ${c};">
            <div><b>${m.description || 'Milestone'}</b> <span class="pill" style="color:${c};border-color:${c}44;background:${c}11;">${m.status}</span></div>
            <div class="muted" style="font-size:11px;margin-top:4px;">ID: ${m.milestone_id} · Valor: ${m.amount || 0} CEDC${m.approved_amount ? ` · Aprovado: ${m.approved_amount} CEDC` : ''}</div>
          </div>`;
        }
      }
      if (st.dispute) {
        const d = st.dispute;
        html += `<div style="margin-top:20px;font-weight:600;margin-bottom:8px;">Disputa</div>
        <div class="box" style="border-left:3px solid var(--danger);">
          <div>Aberta por: <code>${(d.filed_by || '').slice(0, 14)}…</code></div>
          <div class="muted" style="font-size:11px;">Motivo: "${d.reason || '-'}"</div>
          ${d.resolved ? `<div style="margin-top:6px;color:var(--accent2)">✅ Resolvida · Decisão: ${d.decision || '-'}</div>` : '<div class="muted" style="margin-top:6px;">⏳ Aguardando arbitragem</div>'}
        </div>`;
      }

      document.getElementById('contractAuditContent').innerHTML = html;
      document.getElementById('contractAuditModal').style.display = 'block';
    }

    async function loadContracts() {
      const activeAddr = document.getElementById('addr')?.textContent || '';
      const inputAddrEl = document.getElementById('contractsAddress');
      if (activeAddr && inputAddrEl && !inputAddrEl.value.trim()) inputAddrEl.value = activeAddr;
      const addr = (inputAddrEl?.value || activeAddr).trim();
      if (!addr) { document.getElementById('contractsOut').innerHTML = '<span class="muted">Informe um endereço ou ative uma wallet.</span>'; return; }

      const j = await getJson('/contract/list?address=' + encodeURIComponent(addr));
      const items = j.contracts || [];
      if (!items.length) {
        document.getElementById('contractsOut').innerHTML = '<div class="empty-state"><span class="empty-icon">📑</span><p>Nenhum contrato programável encontrado para este endereço.</p></div>';
        loadLegalContracts(addr);
        return;
      }

      const STATUS_LABELS = { awaiting_signatures: 'Aguardando assinaturas', awaiting_funds: 'Aguardando depósito', awaiting_access_grant: 'Aguardando concessão', awaiting_confirmation: 'Aguardando confirmação', active: 'Ativo', milestone_pending: 'Milestone pendente', executing: 'Executando', disputed: 'Em disputa', completed: 'Concluído ✓', cancelled: 'Cancelado', expired: 'Expirado', refunded: 'Reembolsado', failed: 'Falha', draft: 'Rascunho' };
      const STATUS_COLORS = { active: 'var(--accent2)', completed: 'var(--accent2)', awaiting_signatures: '#f59e0b', awaiting_funds: '#f59e0b', awaiting_access_grant: '#f59e0b', awaiting_confirmation: '#f59e0b', milestone_pending: '#f59e0b', executing: 'var(--accent)', disputed: 'var(--danger)', failed: 'var(--danger)', cancelled: 'var(--muted)', expired: 'var(--muted)', refunded: '#60a5fa' };
      const TPL_LABELS = { nda: 'NDA', service: 'Serviço', data_sale: 'Venda de Dado', data_license: 'Licença', sla: 'SLA', royalty: 'Royalties' };

      const rows = items.map(it => {
        const cid = it.contract_id;
        const tpl = it.template_id || '';
        const status = it.status || 'unknown';
        const params = it.params || {};
        const color = STATUS_COLORS[status] || 'var(--muted)';
        const statusLabel = STATUS_LABELS[status] || status;
        const tplLabel = TPL_LABELS[tpl] || tpl.toUpperCase();
        const partiesHtml = Object.entries(it.parties || {}).map(([k, v]) =>
          `<span class="muted">${k}:</span> <code style="font-size:11px;">${String(v).slice(0, 14)}…</code>`
        ).join('&ensp;');
        const escHtml = it.escrow_address ? `<div class="muted" style="font-size:11px;margin-top:3px;">Escrow: <code>${it.escrow_address}</code></div>` : '';
        const titleHtml = params.title ? `<div class="muted" style="font-size:12px;margin-top:3px;">"${params.title}"</div>` : '';
        const amtHtml = params.amount ? `<span class="muted" style="font-size:11px;"> · ${params.amount} CEDC</span>` : '';
        const actions = renderContractActions(cid, tpl, status);

        return `<div class="box" style="margin:10px 0;border-left:3px solid ${color};" data-cid="${cid}" data-tpl="${tpl}" data-status="${status}">
          <div style="display:flex;justify-content:space-between;align-items:start;gap:10px;flex-wrap:wrap;">
            <div>
              <b>${tplLabel}</b>${amtHtml}&ensp;<code style="font-size:11px;color:var(--muted);">${cid.slice(0, 12)}…</code>
              ${titleHtml}
            </div>
            <span class="pill contract-pill" style="color:${color};border-color:${color}44;background:${color}11;white-space:nowrap;">${statusLabel}</span>
          </div>
          <div class="muted" style="margin-top:5px;font-size:11px;">${partiesHtml}</div>
          ${escHtml}
          <div class="contract-actions" style="display:flex;gap:6px;margin-top:10px;flex-wrap:wrap;">${actions}</div>
          <div class="muted" style="margin-top:5px;font-size:12px;" data-contract-msg="1"></div>
        </div>`;
      }).join('');
      document.getElementById('contractsOut').innerHTML = rows;
      // carrega também os contratos jurídicos
      loadLegalContracts(addr)
    }

    async function loadBalance() {
      try {
        const addr = document.getElementById('addr')?.textContent || '';
        const out = document.getElementById('balCoin');
        if (!out) return;
        if (!addr) { out.textContent = '-'; return; }
        const j = await getJson('/token/balance?address=' + encodeURIComponent(addr) + '&token=CEDUCOIN');
        const balStr = String(j.balance ?? 0);
        out.textContent = balStr;
        const hBal = document.getElementById('headerWalletBal');
        if (hBal) hBal.textContent = `${balStr} CEDU`;
      } catch (e) {
        // não derruba UI
      }
    }

    // O endereço da carteira sai do centro da tríade. As mesmas 24 palavras ainda
    // abrem o endereço de antes (uma árvore só): se sobrou saldo lá, oferece trazer.
    const GAS_DO_ENVIO = 0.02;     // taxa de uma transferência (LEDGER_FEE do nó)
    let _antiga = null;            // { carteira, valor }

    function esconderEnderecoAntigo() {
      _antiga = null;
      const c = document.getElementById('cxAntigo');
      if (c) c.style.display = 'none';
    }

    async function conferirEnderecoAntigo() {
      esconderEnderecoAntigo();
      const antiga = _SESSION.antiga;
      if (!antiga || !carteiraAberta()) return;
      if (antiga.endereco === _SESSION.carteira.endereco) return;
      const j = await getJson('/token/balance?address=' + encodeURIComponent(antiga.endereco) + '&token=CEDUCOIN');
      const saldo = Number(j.balance || 0);
      if (!(saldo > 0)) return;
      const livre = Number(j.free === undefined ? saldo : j.free);
      const valor = Math.floor((Math.min(livre, saldo - GAS_DO_ENVIO)) * 1e6) / 1e6;
      const caixa = document.getElementById('cxAntigo');
      const texto = document.getElementById('cxAntigoTexto');
      const botao = document.getElementById('cxAntigoBtn');
      const msg = document.getElementById('cxAntigoMsg');
      if (!caixa || !texto || !botao) return;
      if (msg) { msg.style.display = 'none'; msg.textContent = ''; }
      const curto = antiga.endereco.slice(0, 10) + '…' + antiga.endereco.slice(-6);
      if (valor > 0) {
        _antiga = { carteira: antiga, valor: valor };
        texto.textContent = `Esta carteira tem ${saldo} CEDUCOIN no endereço de antes da tríade (${curto}). `
          + `Dá para trazer ${valor} para o endereço novo; a rede cobra ${GAS_DO_ENVIO} de taxa pelo envio.`;
        botao.style.display = '';
        botao.disabled = false;
      } else {
        texto.textContent = `Esta carteira tem ${saldo} CEDUCOIN no endereço de antes da tríade (${curto}), `
          + 'mas eles ainda estão presos (moedas de teste recém-recebidas). Você pode pedir moedas de teste no endereço novo.';
        botao.style.display = 'none';
      }
      caixa.style.display = 'block';
    }

    async function trazerSaldoAntigo() {
      const msg = document.getElementById('cxAntigoMsg');
      const botao = document.getElementById('cxAntigoBtn');
      const diz = (t, cor) => { if (msg) { msg.style.display = 'block'; msg.textContent = t; msg.style.color = cor || 'var(--muted)'; } };
      if (!_antiga || !carteiraAberta()) return;
      const para = _SESSION.carteira.endereco, valor = _antiga.valor;
      if (botao) botao.disabled = true;
      diz('Assinando com a chave do endereço antigo…');
      try {
        // este pedido é assinado pela carteira ANTIGA: é dela que o saldo sai
        const r = await CapsulaChaves.fetchAssinado(_antiga.carteira, API + '/token/transfer', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ to: para, amount: valor, token: 'CEDUCOIN' }),
          tx: { para: para, valor: CapsulaChaves.paraMicro(valor), token: 'CEDUCOIN' },
        });
        const j = await r.json();
        if (!r.ok) { diz('❌ ' + (j.detail || JSON.stringify(j)), '#f87171'); if (botao) botao.disabled = false; return; }
        diz(`✅ ${valor} CEDUCOIN a caminho do endereço novo. O saldo aparece em alguns segundos.`, '#4ade80');
        if (botao) botao.style.display = 'none';
        _antiga = null;
        setTimeout(() => { loadBalance(); }, 4000);
        setTimeout(() => { loadBalance(); conferirEnderecoAntigo().catch(() => { }); }, 12000);
      } catch (e) {
        diz('❌ Erro de rede. Tente novamente.', '#f87171');
        if (botao) botao.disabled = false;
      }
    }

    function toggleTransferPanel() {
      const panel = document.getElementById('transferPanel');
      if (!panel) return;
      const visible = panel.style.display !== 'none';
      panel.style.display = visible ? 'none' : 'block';
      if (!visible) {
        const toEl = document.getElementById('transferTo');
        const amtEl = document.getElementById('transferAmount');
        const msg = document.getElementById('transferMsg');
        if (toEl) toEl.value = '';
        if (amtEl) amtEl.value = '';
        if (msg) { msg.style.display = 'none'; msg.textContent = ''; }
      }
    }

    async function doTransfer() {
      const from = (document.getElementById('addr')?.textContent || '').trim();
      const to = (document.getElementById('transferTo')?.value || '').trim();
      const amount = parseFloat(document.getElementById('transferAmount')?.value || '0');
      const msg = document.getElementById('transferMsg');

      if (!from || !carteiraAberta()) { showToast('Sessão expirada. Faça login novamente.'); return; }
      if (!to) { showToast('Informe o endereço do destinatário.'); return; }
      if (!amount || amount <= 0) { showToast('Informe uma quantidade válida.'); return; }

      if (msg) { msg.style.display = 'block'; msg.textContent = 'Enviando…'; msg.style.color = 'var(--muted)'; }

      const body = { to, amount, token: 'CEDUCOIN' };

      try {
        const r = await apiFetch(API + '/token/transfer', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
          tx: { para: to, valor: CapsulaChaves.paraMicro(amount), token: 'CEDUCOIN' },
        });
        const j = await r.json();
        if (!r.ok) {
          const detail = j.detail || JSON.stringify(j);
          if (msg) { msg.textContent = '❌ ' + detail; msg.style.color = '#f87171'; }
        } else {
          if (msg) {
            msg.textContent = `✅ ${amount} CEDUCOIN enviados para ${to.slice(0, 20)}…`;
            msg.style.color = '#4ade80';
          }
          showToast('Transferência realizada!');
          await loadBalance();
          const toEl = document.getElementById('transferTo');
          const amtEl = document.getElementById('transferAmount');
          if (toEl) toEl.value = '';
          if (amtEl) amtEl.value = '';
        }
      } catch (e) {
        if (msg) { msg.textContent = '❌ Erro de rede. Tente novamente.'; msg.style.color = '#f87171'; }
      }
    }

    async function loadLedgerStatus() {
      try {
        const s = await getJson('/ledger/status');
        document.getElementById('stBlocks').textContent = String(s.total_blocks);
        document.getElementById('stPending').textContent = String(s.pending_events);
        document.getElementById('stInterval').textContent = String(s.mine_interval_seconds) + 's';
        document.getElementById('stThreshold').textContent = String(s.mine_threshold_events);
        document.getElementById('stNext').textContent = String(s.seconds_to_next_tick) + 's';
      } catch (e) { }
    }

    async function loadEventProof() {
      try {
        const h = (document.getElementById('eventHashInput')?.value || '').trim();
        const out = document.getElementById('eventProofOut');
        if (!out) return;
        out.textContent = '';
        if (!h) { out.textContent = 'Cole o código de verificação do evento.'; return; }
        const j = await getJson('/events/proof?event_hash=' + encodeURIComponent(h));
        out.textContent = JSON.stringify(j, null, 2);
        showToast('Prova carregada.');
      } catch (e) {
        setErr(friendlyError(e));
      }
    }

    async function loadPendingEvents() {
      try {
        const el = document.getElementById('pendingOut');
        if (!el) return;
        const j = await getJson('/ledger/pending?limit=200');
        const events = j.events || [];
        if (!events.length) { el.innerHTML = '<span class="muted">(mempool vazia)</span>'; return; }
        const rows = events.map(e => {
          const bid = (e.bid != null ? `bid=${e.bid}` : '');
          const ts = e.timestamp ? new Date(e.timestamp * 1000).toLocaleString('pt-BR') : '';
          const fp = e.fingerprint ? `<span class="muted">${e.fingerprint.slice(0, 8)}</span>` : '';
          return `<div style="display:flex;align-items:center;gap:8px;padding:5px 0;border-bottom:1px solid var(--border);">
            ${evBadge(e.type || e.event)}
            ${fp}
            <span class="muted" style="font-size:11px;">${bid}</span>
            <span class="muted" style="font-size:11px;margin-left:auto;">${ts}</span>
          </div>`;
        }).join('');
        el.innerHTML = rows;
      } catch (e) { /* não derruba a UI */ }
    }

    // Estado de paginação do explorer
    let _blocksOffset = 0;
    const _BLOCKS_PAGE = 10;

    function prettyBlockJson(bj) {
      const clone = JSON.parse(JSON.stringify(bj));
      if (clone && Array.isArray(clone.events)) {
        for (const ev of clone.events) {
          if (ev && ev.meta && typeof ev.meta === 'object') {
            for (const k of Object.keys(ev.meta)) {
              const v = ev.meta[k];
              if (typeof v === 'string' && v.length > 220) {
                ev.meta[k] = v.slice(0, 120) + '…' + v.slice(-40);
              }
            }
          }
        }
      }
      if (clone && clone.quorum && clone.quorum.votes && Array.isArray(clone.quorum.votes)) {
        clone.quorum = {
          mode: clone.quorum.mode,
          total_nodes: clone.quorum.total_nodes,
          approvals: clone.quorum.approvals,
          collected_at: clone.quorum.collected_at,
          votes: clone.quorum.votes.map(v => ({ node_id: v.node_id, ok: v.ok, detail: v.detail, latency_ms: v.latency_ms })),
        };
      }
      return JSON.stringify(clone, null, 2);
    }

    async function loadBlocks(append = false) {
      setErr('');
      const out = document.getElementById('blocksOut');
      const details = document.getElementById('blockDetails');
      if (!append) {
        _blocksOffset = 0;
        out.innerHTML = '<div class="shimmer" style="height:80px;"></div>';
        details.textContent = '';
      }

      await loadLedgerStatus();

      // Carrega stats do ledger
      try {
        const stats = await getJson('/ledger/stats');
        const statsEl = document.getElementById('ledgerStatsOut');
        if (statsEl) {
          const types = Object.entries(stats.event_types || {})
            .map(([k, v]) => evBadge(k) + ` <span class="muted" style="font-size:11px;">${v}</span>`)
            .join('  ');
          statsEl.innerHTML = `
            <div class="stats-grid" style="margin-bottom:10px;">
              <div class="stat-card c-purple">
                <div class="stat-value">${stats.total_blocks}</div>
                <div class="stat-label">Blocos</div>
              </div>
              <div class="stat-card c-green">
                <div class="stat-value">${stats.total_events}</div>
                <div class="stat-label">Eventos</div>
              </div>
              <div class="stat-card c-blue">
                <div class="stat-value">${stats.unique_addresses}</div>
                <div class="stat-label">Endereços</div>
              </div>
              <div class="stat-card c-amber">
                <div class="stat-value">${stats.pending_events}</div>
                <div class="stat-label">Mempool</div>
              </div>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">${types}</div>
          `;
        }
      } catch (e) { /* stats opcionais */ }

      const j = await getJson(`/chain/blocks?limit=${_BLOCKS_PAGE}&offset=${_blocksOffset}`);
      if (!j.blocks || !j.blocks.length) {
        if (!append) out.innerHTML = '<div class="muted">Nenhum bloco encontrado.</div>';
        return;
      }

      const rows = j.blocks.map(b => {
        const idx = (b.index != null ? b.index : b.height);
        const h = (b.hash || b.block_hash || '').slice(0, 16);
        const prev = (b.prev_hash || b.previous_hash || '').slice(0, 16);
        const mr = (b.merkle_root || '').slice(0, 12);
        const evc = (b.events_count != null ? b.events_count : (Array.isArray(b.events) ? b.events.length : 0));
        const t = b.timestamp ? new Date(b.timestamp * 1000).toLocaleString('pt-BR') : '-';
        const legado = b.path && b.path.endsWith('.json') ? ' <span title="formato legado" class="muted">[json]</span>' : '';
        return `
        <tr>
          <td><code>${idx}</code>${legado}</td>
          <td><code>${h}…</code></td>
          <td class="muted"><code>${prev}…</code></td>
          <td class="muted">${evc}</td>
          <td class="muted"><code>${mr}…</code></td>
          <td class="muted">${t}</td>
          <td></td>
        </tr>`;
      }).join('');

      const total = j.total || 0;
      const shown = _blocksOffset + j.blocks.length;

      if (!append) {
        out.innerHTML = `
          <div class="muted" style="margin-bottom:8px;">Exibindo ${shown} de ${total} blocos</div>
          <table>
            <thead><tr><th>Altura</th><th>Hash</th><th>Prev</th><th>Eventos</th><th>Merkle</th><th>Data</th><th></th></tr></thead>
            <tbody id="blocksTableBody">${rows}</tbody>
          </table>
          <div id="loadMoreWrap" style="margin-top:10px;"></div>`;
      } else {
        const tbody = document.getElementById('blocksTableBody');
        if (tbody) tbody.insertAdjacentHTML('beforeend', rows);
        const wrap = document.getElementById('loadMoreWrap');
        if (wrap) wrap.innerHTML = '';
      }

      _blocksOffset = shown;

      // Botão "carregar mais"
      if (shown < total) {
        const wrap = document.getElementById('loadMoreWrap');
        if (wrap) {
          wrap.innerHTML = `<button class="btn-mini" id="btnLoadMore">Carregar mais (${total - shown} restantes)</button>`;
          wrap.querySelector('#btnLoadMore').addEventListener('click', () => loadBlocks(true));
        }
      }

      out.querySelectorAll('button[data-path]').forEach(btn => {
        btn.addEventListener('click', async () => {
          try {
            const path = btn.getAttribute('data-path');
            const bj = await getJson('/chain/block?path=' + path);
            details.textContent = prettyBlockJson(bj);
            showToast('Bloco carregado.');
          } catch (e) {
            setErr(friendlyError(e));
          }
        });
      });
    }

    async function listBids() {
      setErr('');
      if (!carteiraAberta()) throw new Error('Ative uma wallet antes.');
      const body = getBody();

      const r = await postJson('/bids/list', body);
      const j = await r.json();

      const el = document.getElementById('bids');
      if (!j.bids.length) {
        el.innerHTML = `<div class="muted">Nenhum BID encontrado em <code>shards/wallet_${j.fingerprint}/</code></div>`;
        return;
      }

      const rows = j.bids.map(b => {
        const fname = b.filename || "(sem nome)"
        const storageBadge =
          b.reference ? "🔗 Ref"
            : b.storage_mode === "public" ? "🌍 Público"
              : "🔒 Privado"
        const dateStr = b.timestamp ? new Date(b.timestamp * 1000).toLocaleDateString('pt-BR') : '-'

        return `<div style="display:flex;align-items:center;gap:10px;padding:8px 4px;border-bottom:1px solid rgba(255,255,255,0.06);">
          <code class="muted" style="font-size:11px;min-width:22px;">${String(b.bid).padStart(2, '0')}</code>
          <div style="flex:1;min-width:0;">
            <div style="font-weight:600;font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${fname}</div>
            <div class="muted" style="font-size:10px;">${storageBadge} • ${dateStr} • 👁 ${b.views || 0}</div>
          </div>
          <div style="display:flex;gap:5px;flex-shrink:0;">
            <button data-bid="${b.bid}" class="btnView btn-mini btn-primary">👁 Ver</button>
            <button data-bid="${b.bid}" class="btnDownload btn-mini">⬇</button>
            <button data-bid="${b.bid}" data-filename="${b.filename || ''}" data-size="${b.size_original || b.size || 0}" data-ts="${b.timestamp || ''}" data-access="${b.access_mode || ''}" class="btnManifest btn-mini">Info</button>
          </div>
        </div>`;
      }).join('');

      el.innerHTML = `<div style="margin-top:8px;">${rows}</div>`;

      function renderPreview(url, filename, mime) {
        document.getElementById('previewCard').style.display = '';
        const p = document.getElementById('preview');
        p.innerHTML = '';

        const boxTop = document.createElement('div');
        boxTop.className = 'box';
        boxTop.innerHTML = `<div style="display:flex; align-items:center; justify-content:space-between; gap:12px;">
        <div>
          <div style="font-size:12px; color:var(--muted);">Arquivo</div>
          <div style="margin-top:4px;"><code>${filename}</code></div>
          <div class="muted" style="margin-top:6px;">Tipo: <code>${mime || 'desconhecido'}</code></div>
        </div>
        <div style="display:flex; gap:8px; flex-wrap:wrap; justify-content:flex-end;">
          <a class="pill" href="${url}" target="_blank" rel="noopener" style="text-decoration:none;">Abrir</a>
        </div>
      </div>`;
        p.appendChild(boxTop);

        const box = document.createElement('div');
        box.className = 'box';
        p.appendChild(box);

        if (mime && mime.startsWith('image/')) {
          const img = document.createElement('img');
          img.src = url;
          img.alt = filename;
          img.style.maxWidth = '100%';
          img.style.borderRadius = '12px';
          box.appendChild(img);
          return;
        }

        if (mime === 'application/pdf') {
          const iframe = document.createElement('iframe');
          iframe.src = url;
          iframe.style.width = '100%';
          iframe.style.height = '70vh';
          iframe.style.border = '0';
          iframe.style.borderRadius = '12px';
          box.appendChild(iframe);
          return;
        }

        if (mime && (mime.startsWith('text/') || mime === 'application/json')) {
          fetch(url).then(r => r.text()).then(t => {
            const pre = document.createElement('pre');
            pre.textContent = t;
            pre.style.whiteSpace = 'pre-wrap';
            pre.style.margin = '0';
            box.appendChild(pre);
          }).catch(() => {
            box.textContent = 'Falha ao carregar preview.';
          });
          return;
        }

        box.innerHTML = `<div class="muted">Este tipo de arquivo não permite visualização direta. <br>Clique em <b>"Abrir"</b> para baixar ou visualizar no navegador.</div>`;
      }

      async function materializeBid(bid, { download }) {
        const r = await postJson('/bid/materialize', getBodyComSeed({ bid }));
        const blob = await r.blob();
        const dispo = r.headers.get('content-disposition') || '';
        const mime = r.headers.get('content-type') || '';

        let filename = 'capsula.bin';
        const m = dispo.match(/filename="?([^\"]+)"?/i);
        if (m) filename = m[1];

        const url = URL.createObjectURL(blob);
        renderPreview(url, filename, mime);

        if (download) {
          const a = document.createElement('a');
          a.href = url;
          a.download = filename;
          a.style.display = 'none';
          document.body.appendChild(a);
          a.click();
          a.remove();
        }

        setTimeout(() => URL.revokeObjectURL(url), 60_000);
        return { filename, mime };
      }

      el.querySelectorAll('.btnView').forEach(btn => {
        btn.addEventListener('click', async () => {
          try {
            setErr('');
            const bid = parseInt(btn.getAttribute('data-bid'), 10);
            await materializeBid(bid, { download: false });
            showToast('Pronto.');
          } catch (e) {
            setErr(friendlyError(e));
          }
        });
      });

      el.querySelectorAll('.btnDownload').forEach(btn => {
        btn.addEventListener('click', async () => {
          try {
            setErr('');
            const bid = parseInt(btn.getAttribute('data-bid'), 10);
            await materializeBid(bid, { download: true });
            showToast('Download iniciado.');
          } catch (e) {
            setErr(friendlyError(e));
          }
        });
      });

      el.querySelectorAll('.btnManifest').forEach(btn => {
        btn.addEventListener('click', async () => {
          try {
            setErr('');
            const bid = parseInt(btn.getAttribute('data-bid'), 10);
            const r = await postJson('/bid/manifest', getBodyComSeed({ bid }));
            const j2 = await r.json();
            const m = j2.manifest || {};

            // Extrair apenas campos seguros — zero informação interna
            const shardsCount = m.shards_count || (m.shards || []).length || 0;
            const sizeOrig = m.size_original || 0;
            const access = m.access_mode || 'private';
            const storageNodes = Object.keys(m.storage_nodes || {}).length;
            const nodesLabel = storageNodes > 0 ? storageNodes : shardsCount; // fallback: 1 nó por fragmento

            // Renderizar visual conceitual
            const details = document.getElementById('fileDistDetails');
            const out = document.getElementById('fileDistOut');
            if (!out || !details) return;

            const sizeKb = sizeOrig ? (sizeOrig / 1024).toFixed(1) : '?';
            const accessIcon = access === 'private' ? '🔒' : '🌍';
            const accessLabel = access === 'private' ? 'Privado' : 'Público';

            // Ícones de nó (um círculo por fragmento, genérico)
            const nodeIcons = Array.from({ length: shardsCount }, (_, i) =>
              `<div class="dist-node" title="Fragmento ${i + 1}">⬡</div>`
            ).join('');

            out.innerHTML = `
              <p class="muted" style="font-size:13px; margin:0 0 14px; line-height:1.7;">
                Este arquivo foi transformado em um <b style="color:rgba(255,255,255,0.85);">fractal</b> e está espalhado pela rede nos nós — nenhum deles possui o arquivo completo. Somente você, com suas palavras secretas, consegue reunir as partes.
              </p>
              <div class="dist-grid">
                <div class="dist-stat">
                  <span class="dist-val">${shardsCount}</span>
                  <span class="dist-label">fractais na rede</span>
                </div>
                <div class="dist-stat">
                  <span class="dist-val">${sizeKb} KB</span>
                  <span class="dist-label">tamanho original</span>
                </div>
                <div class="dist-stat">
                  <span class="dist-val">${accessIcon}</span>
                  <span class="dist-label">${accessLabel}</span>
                </div>
              </div>
              <div class="dist-nodes">${nodeIcons}</div>
            `;

            details.style.display = '';
            details.open = true;
          } catch (e) {
            setErr(friendlyError(e));
          }
        });
      });
    }

    document.getElementById('btnActivate').addEventListener('click', async () => {
      try { await activate(); showToast('Identidade ativa!'); } catch (e) { setErr(friendlyError(e)); }
    });

    document.getElementById('btnList').addEventListener('click', async () => {
      try { await activate(); await listBids(); } catch (e) { setErr(friendlyError(e)); }
    });

    document.getElementById('copyFp').addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(document.getElementById('fp').textContent);
        showToast('Identidade digital copiada.');
      } catch {
        showToast('Falha ao copiar.');
      }
    });

    document.getElementById('copyAddr').addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(document.getElementById('addr').textContent);
        showToast('Endereço copiado.');
      } catch {
        showToast('Falha ao copiar.');
      }
    });

    document.getElementById('btnRefreshBalance').addEventListener('click', async () => {
      await loadBalance();
    });

    document.getElementById('copyAirdropWallet').addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(document.getElementById('airdropWallet').textContent);
        showToast('Wallet de airdrop copiada.');
      } catch {
        showToast('Falha ao copiar.');
      }
    });

    document.getElementById('copyCeducoin').addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(document.getElementById('ceducoinContract').textContent);
        showToast('Contract copiado.');
      } catch {
        showToast('Falha ao copiar.');
      }
    });

    document.getElementById('copyDonateBtc').addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(document.getElementById('donateBtc').textContent);
        showToast('BTC copiado.');
      } catch {
        showToast('Falha ao copiar.');
      }
    });

    // (QR codes removidos por enquanto)

    async function newWallet() {
      setErr('');
      // Se já houver sessão, avisa: criar conta nova é TROCAR de identidade.
      // Sem isso, activate() usaria a seed antiga (ela tem precedência sobre o
      // campo) e a tela mostraria 12 palavras novas para uma conta que não é a
      // ativa — o usuário anotaria a seed errada e perderia o acesso.
      if (_SESSION.carteira) {
        const ok = confirm(
          'Você já está usando uma conta.\n\n' +
          'Criar uma conta nova troca de identidade: os arquivos e o saldo da ' +
          'conta atual continuam só na seed atual.\n\n' +
          'Já anotou a seed atual? Continuar?'
        );
        if (!ok) return;
        _SESSION.carteira = null;
        _SESSION.antiga = null;
      }

      // A seed é gerada NO NAVEGADOR (128 bits do gerador criptográfico dele).
      // Antes vinha do nó, que ficava sabendo as 12 palavras da conta nova.
      const j = { mnemonic: await CapsulaChaves.gerar() };
      document.getElementById('mnemonic').value = j.mnemonic;
      await activate();
      showToast('Sua Identidade foi criada com sucesso!');
      // mostra as 12 palavras explicitamente
      // As palavras aparecem na própria aba da carteira. Antes iam para a aba
      // de documentos, que a pessoa não estava olhando.
      const naCarteira = document.getElementById('cxPalavrasNovas');
      if (naCarteira) naCarteira.style.display = '';
      else document.getElementById('previewCard').style.display = '';
      const p = naCarteira || document.getElementById('preview');
      p.innerHTML = `
      <div class="box" style="background: rgba(124,58,237,0.05); border-color: var(--accent);">
        <h3 style="margin-top:0;">🛡️ Sua Chave de Acesso</h3>
        <p class="muted">Essas 24 palavras são o único acesso à sua carteira. <b>Anote-as em um papel e guarde em segredo.</b> Se você as perder, ninguém consegue recuperar.</p>
        <pre style="white-space: pre-wrap; margin: 12px 0; padding:12px; background:rgba(0,0,0,0.2); border-radius:8px; font-weight:600; color:#fff; font-size:16px; text-align:center;">${j.mnemonic}</pre>
        <div class="actions" style="justify-content:center;">
          <button class="btn-primary" onclick="navigator.clipboard.writeText('${j.mnemonic}'); showToast('Copiado para a área de transferência!')">Copiar Palavras Secretas</button>
          <button class="btn-ghost" onclick="esconderPalavrasNovas()">Já anotei, esconder</button>
        </div>
      </div>
    `;
    }

    async function uploadFile() {
      setErr('');
      const fileEl = document.getElementById('fileInput');
      if (!fileEl.files || !fileEl.files[0]) throw new Error('Selecione um arquivo.');

      if (!carteiraAberta()) throw new Error('Ative uma wallet antes do upload.');
      // enviar arquivo: a cifra roda no nó, com a seed — só no seu próprio nó
      const body = getBodyComSeed();

      const fd = new FormData();
      fd.append('mnemonic', body.mnemonic);
      fd.append('passphrase', body.passphrase);
      fd.append('access_mode', (document.getElementById('uploadMode')?.value || 'private'));
      fd.append('file', fileEl.files[0]);

      const r = await fetch(API + '/bid/upload', { method: 'POST', headers: authHeaders(), body: fd });
      const ct = r.headers.get('content-type') || '';
      if (!r.ok) {
        let detail = r.status + ' ' + r.statusText;
        try {
          if (ct.includes('application/json')) {
            const j = await r.json();
            detail = j.detail || JSON.stringify(j);
          } else {
            detail = await r.text();
          }
        } catch (e) { }
        throw new Error(detail);
      }
      const j = await r.json();

      if (j && j.duplicate_detected) {
        const orig = j.original || {};
        const when = orig.timestamp ? new Date(orig.timestamp * 1000).toLocaleString('pt-BR') : '-';

        if (j.not_allowed) {
          const msg = `⚠ Este arquivo PUBLIC já existe no registry (ledger).\n\nOriginal: ${orig.address || ''} (fp ${orig.fingerprint || ''}) BID ${orig.bid || ''}\nData: ${when}\n\nAção bloqueada: não é permitido subir o mesmo conteúdo novamente como PUBLIC.`;
          const fp0 = orig.fingerprint || '';
          const bid0 = orig.bid || '';
          const fh0 = j.file_hash || '';
          const publicUrl = (fp0 && bid0) ? (API + `/bid/public?fingerprint=${encodeURIComponent(fp0)}&bid=${encodeURIComponent(bid0)}`) : null;
          const regUrl = fh0 ? (API + `/registry/file?file_hash=${encodeURIComponent(fh0)}`) : null;

          document.getElementById('uploadOut').innerHTML = `
          <div class="box">
            <div style="white-space:pre-wrap">${msg}</div>
            <div style="display:flex; gap:8px; margin-top:10px; flex-wrap:wrap">
              ${publicUrl ? `<button class="btn-mini" id="btnOpenOriginal">Abrir original (public)</button>` : ''}
              ${regUrl ? `<button class="btn-mini" id="btnViewRegistry">Ver registry</button>` : ''}
            </div>
          </div>
        `;
          try {
            if (publicUrl) document.getElementById('btnOpenOriginal').onclick = () => window.open(publicUrl, '_blank');
            if (regUrl) document.getElementById('btnViewRegistry').onclick = () => window.open(regUrl, '_blank');
          } catch (e) { }

          throw new Error('Upload bloqueado: conteúdo PUBLIC duplicado');
        }

        const recommended = (j.recommended_decision || 'COPY_PRIVATE');
        const label = (recommended === 'COPY_PRIVATE') ? 'criar uma cópia PRIVADA (com shards locais)' : 'criar uma cópia por referência (PUBLIC)';
        const msg = `⚠ Este arquivo já existe no registry (ledger).\n\nOriginal: ${orig.address || ''} (fp ${orig.fingerprint || ''}) BID ${orig.bid || ''}\nData: ${when}\n\nDeseja confirmar para ${label}?`;
        const ok = window.confirm(msg);
        if (!ok) {
          document.getElementById('uploadOut').innerHTML = `<span class="muted">Upload cancelado. Nenhuma cópia criada.</span>`;
          return;
        }
        // Reenvia forçando criação de cópia (decisão explícita do usuário)
        fd.append('force_copy', 'true');
        const r2 = await fetch(API + '/bid/upload', { method: 'POST', headers: authHeaders(), body: fd });
        const j2 = await r2.json();
        document.getElementById('uploadOut').innerHTML = `Cópia criada. BID <code>${j2.bid}</code> → <code>${j2.filename}</code>`;
        showToast('Cópia criada.');
        await listBids();
        refreshUploadQuota().catch(() => { });
        return;
      }

      document.getElementById('uploadOut').innerHTML = `BID <code>${j.bid}</code> criado: <code>${j.filename}</code> (${j.size_original} bytes)`;
      showToast('Upload concluído.');
      await listBids();
      refreshUploadQuota().catch(() => { });
    }

    document.getElementById('btnNewWallet').addEventListener('click', async () => {
      // só existe um tipo de carteira à vista: cria direto, sem perguntar o tipo
      try { await newWalletCommon(); } catch (e) { setErr(friendlyError(e)); }
    });

    document.getElementById('btnUpload').addEventListener('click', async () => {
      try { await uploadFile(); } catch (e) { setErr(friendlyError(e)); }
    });

    document.addEventListener('change', (ev) => {
      if (ev.target && ev.target.id === 'accessFilter') {
        try { searchCase(); } catch { }
      }
    });

    document.getElementById('btnCreateSignLink').addEventListener('click', async () => {
      try { await createSignLink(); } catch (e) { setErr(friendlyError(e)); }
    });

    document.getElementById('btnCopySignLink').addEventListener('click', async () => {
      try { await copySignLink(); } catch (e) { setErr(friendlyError(e)); }
    });

    document.getElementById('btnLoadBlocks').addEventListener('click', async () => {
      try { await loadBlocks(); } catch (e) { setErr(friendlyError(e)); }
    });

    document.getElementById('btnLoadPending').addEventListener('click', async () => {
      try { await loadPendingEvents(); showToast('Fila de registros atualizada.'); } catch (e) { }
    });

    document.getElementById('btnEventProof').addEventListener('click', async () => {
      await loadEventProof();
    });

    document.getElementById('btnMineNow').addEventListener('click', async () => {
      try {
        setErr('');
        await postJson('/ledger/mine', {});
        showToast('Confirmação de bloco solicitada.');
        await loadBlocks();
      } catch (e) { setErr(friendlyError(e)); }
    });

    document.getElementById('btnMarketRefresh').addEventListener('click', async () => {
      try { await loadMarketListings(); } catch (e) { setErr(friendlyError(e)); }
    });

    document.getElementById('btnMarketList').addEventListener('click', async () => {
      try { await marketList(); } catch (e) { setErr(friendlyError(e)); }
    });

    document.getElementById('btnMarketUnlist').addEventListener('click', async () => {
      try { await marketUnlist(); } catch (e) { setErr(friendlyError(e)); }
    });


    function formatBytes(n) {
      try {
        const v = Number(n)
        if (!isFinite(v)) return String(n ?? '-')
        const units = ['B', 'KB', 'MB', 'GB', 'TB']
        let x = v, i = 0
        while (x >= 1024 && i < units.length - 1) { x /= 1024; i++ }
        return (i === 0 ? String(x.toFixed(0)) : String(x.toFixed(2))) + ' ' + units[i]
      } catch { return String(n ?? '-') }
    }

    async function loadNodeDashboard() {
      try {
        setErr('')
        const [ledger, blocks, storage] = await Promise.all([
          getJson('/ledger/status').catch(() => null),
          getJson('/chain/blocks?limit=1').catch(() => null),
          getJson('/node/storage/status').catch(() => null),
        ])

        if (ledger) {
          try { document.getElementById('nodeTotalNodes').textContent = String(ledger.total_nodes ?? '-') } catch { }
          try { document.getElementById('nodeTotalBlocks').textContent = String(ledger.total_blocks ?? '-') } catch { }
        }

        if (blocks) {
          try { document.getElementById('nodeActiveNodes').textContent = String(blocks.nodes_active ?? '-') } catch { }
        }

        if (storage) {
          try { document.getElementById('nodeShardsDir').textContent = String(storage.shards_dir ?? '-') } catch { }
          try { document.getElementById('nodeShardsCount').textContent = String(storage.shards_count ?? '-') } catch { }
          try { document.getElementById('nodeShardsBytes').textContent = formatBytes(storage.shards_bytes ?? '-') } catch { }
        }

        const grid = document.getElementById('nodeStatusGrid')
        if (grid) {
          const shardDirs = storage
            ? (storage.shards_dirs || [storage.shards_dir]).filter(Boolean)
            : []
          const pendingEvents = ledger?.pending_events ?? '—'
          const interval = ledger?.mine_interval_seconds != null ? ledger.mine_interval_seconds + 's' : '—'
          const nextTick = ledger?.seconds_to_next_tick != null ? ledger.seconds_to_next_tick + 's' : '—'
          const headHash = ledger?.head_hash ? ledger.head_hash.slice(0, 20) + '…' : '—'

          grid.innerHTML = `
            <div class="stats-grid">
              <div class="stat-card c-purple">
                <div class="stat-value">${ledger?.total_blocks ?? '—'}</div>
                <div class="stat-label">Blocos</div>
              </div>
              <div class="stat-card c-green">
                <div class="stat-value">${ledger?.total_nodes ?? '1'}</div>
                <div class="stat-label">Nós</div>
              </div>
              <div class="stat-card c-blue">
                <div class="stat-value">${pendingEvents}</div>
                <div class="stat-label">Mempool</div>
              </div>
              <div class="stat-card c-amber">
                <div class="stat-value">${storage ? formatBytes(storage.shards_bytes ?? 0) : '—'}</div>
                <div class="stat-label">Storage</div>
              </div>
            </div>
            <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-top:10px;">
              <div style="border:1px solid var(--border); border-radius:10px; padding:12px; background:rgba(255,255,255,0.03);">
                <div class="muted" style="font-size:11px; text-transform:uppercase; letter-spacing:0.5px; margin-bottom:8px;">Ledger</div>
                <div class="kvs" style="margin-top:0;">
                  <div class="k">Intervalo</div><div><code>${interval}</code></div><div></div>
                  <div class="k">Próx. tick</div><div><code>${nextTick}</code></div><div></div>
                  <div class="k">Head hash</div><div><code>${headHash}</code></div><div></div>
                </div>
              </div>
              <div style="border:1px solid var(--border); border-radius:10px; padding:12px; background:rgba(255,255,255,0.03);">
                <div class="muted" style="font-size:11px; text-transform:uppercase; letter-spacing:0.5px; margin-bottom:8px;">Storage</div>
                <div class="kvs" style="margin-top:0;">
                  <div class="k">Shards</div><div><code>${storage?.shards_count ?? '—'}</code></div><div></div>
                  <div class="k">Total</div><div><code>${storage ? formatBytes(storage.shards_bytes ?? 0) : '—'}</code></div><div></div>
                </div>
                ${shardDirs.length ? `<div class="muted" style="font-size:11px; margin-top:8px;">${shardDirs.map(d => `<code style="margin-top:3px; font-size:10px;">${d}</code>`).join('')}</div>` : ''}
              </div>
            </div>
          `
        }

        showToast('Node atualizado.')
      } catch (e) {
        setErr(friendlyError(e))
      }
    }


    document.getElementById('btnNodeRefresh')?.addEventListener('click', async () => {
      await loadNodeDashboard()
    })

    function clearSensitiveUI() {
      try { document.getElementById('mnemonic').value = ''; } catch { }
      try { document.getElementById('passphrase').value = ''; } catch { }
      try { document.getElementById('preview').innerHTML = ''; document.getElementById('previewCard').style.display = 'none'; } catch { }
      try { document.getElementById('manifestOut').textContent = ''; } catch { }
      try { document.getElementById('uploadOut').innerHTML = ''; } catch { }

      // Limpa o nome do último arquivo selecionado no input[type=file]
      try { document.getElementById('fileInput').value = ''; } catch { }

      // não apagamos SESSION_TOKEN aqui; só limpamos segredos (seed).
    }

    // Defesa contra “restore” do navegador (bfcache / refresh) que repopula formulários.
    window.addEventListener('pageshow', (ev) => {
      if (ev.persisted) clearSensitiveUI();
    });

    // Limpa seed no primeiro load também (evita que refresh deixe 12 palavras na tela).
    clearSensitiveUI();
    // Tab inicial
    showTab('wallet');

    checkHealth();
    setInterval(checkHealth, 5000);

    loadLedgerStatus().catch(() => { });
    setInterval(loadLedgerStatus, 1000);
    setInterval(loadBalance, 5000);
    setInterval(loadPendingEvents, 3000);

    // Carrega blocos automaticamente
    loadBlocks().catch(() => { });
    loadPendingEvents().catch(() => { });

    // ================= CAPSULA SIGNATURE =================

    async function createSignLink() {
      try {
        setErr('');
        const bid = parseInt(document.getElementById('linkBid').value || document.getElementById('signBid').value, 10);
        if (!bid) throw new Error('Informe o número do documento.');
        // o papel do CONVIDADO (antes usava o papel de quem assina agora, o mesmo campo)
        const role = document.getElementById('linkRole').value;
        if (!role) throw new Error('Escolha o papel de quem vai assinar.');
        const r = await postJson('/sign/link', getBody({ bid, role }));
        const j = await r.json();
        document.getElementById('signLinkOut').textContent = j.sign_url
          ? j.sign_url + '   (para assinar como ' + (_ROTULO_PAPEL[j.papel] || j.papel) + ')' : '';
        const aviso = document.getElementById('signLinkAviso');
        if (aviso) aviso.textContent = j.aviso || '';
        showToast('Link gerado.');
      } catch (e) {
        setErr(friendlyError(e));
      }
    }

    async function copySignLink() {
      try {
        const t = (document.getElementById('signLinkOut').textContent || '').split(/\s+/)[0];
        if (!t) throw new Error('Nada para copiar');
        await navigator.clipboard.writeText(t);
        showToast('Link copiado.');
      } catch (e) {
        showToast('Falha ao copiar.');
      }
    }

    async function signContract() {
      try {
        const bid = parseInt(document.getElementById("signBid").value);
        const role = document.getElementById("signRole").value;

        if (!bid) throw new Error("Informe o número do documento.");
        if (!carteiraAberta()) throw new Error("Ative uma wallet antes.");

        // o dono assina no navegador, sobre os dados do próprio documento
        const fp = _SESSION.carteira.fingerprint;
        const prova = await getJson(`/contract/proof?fingerprint=${encodeURIComponent(fp)}&bid=${bid}`);
        const assinatura = await _SESSION.carteira.assinarDocumento({
          merkle_root: prova.document.merkle_root, file_hash: prova.document.file_hash,
          papel: role, dono_fingerprint: fp, bid,
        });
        const r = await postJson("/sign/merkle", { bid, role, assinatura });
        const j = await r.json();

        document.getElementById("contractOut").textContent =
          JSON.stringify(j, null, 2);

        showToast("Contrato assinado");
      } catch (e) {
        setErr(friendlyError(e));
      }
    }

    async function checkContractStatus() {
      try {
        const bid = document.getElementById("signBid").value;
        const fp = document.getElementById("fp").textContent;

        const j = await getJson(`/contract/status?fingerprint=${fp}&bid=${bid}`);

        document.getElementById("contractOut").textContent =
          JSON.stringify(j, null, 2);
      } catch (e) {
        setErr(friendlyError(e));
      }
    }

    async function checkContractProof() {
      try {
        const bid = document.getElementById("signBid").value;
        const fp = document.getElementById("fp").textContent;

        const j = await getJson(`/contract/proof?fingerprint=${fp}&bid=${bid}`);

        document.getElementById("contractOut").textContent =
          JSON.stringify(j, null, 2);
      } catch (e) {
        setErr(friendlyError(e));
      }
    }

    // ================= NORMALIZA FINGERPRINT =================
    function normalizeFingerprint(fp) {
      if (!fp) return ""

      return fp
        .replace("CAPS", "") // remove prefixo CAPS
        .slice(0, 8)         // pega só 8 chars
    }

    // ================= CASE STATUS HELPER =================
    // Fonte única de verdade para status do processo
    function getCaseStatus(data) {
      if (!data) return "pending"

      return data.contract_status === "sealed"
        ? "sealed"
        : "pending"
    }

    // retorna HTML pronto do badge
    function getCaseStatusBadge(data) {
      const status = getCaseStatus(data)

      return status === "sealed"
        ? `<div class="case-status status-sealed">SELADO</div>`
        : `<div class="case-status status-pending">PENDENTE</div>`
    }

    function formatSignatureEvent(e) {
      const ts = e.timestamp ? new Date(e.timestamp * 1000).toLocaleString('pt-BR') : ''
      const role = e.meta?.role ? ` — role ${e.meta.role}` : ''
      const ip = e.meta?.ip ? ` — IP ${e.meta.ip}` : ''
      return `• ${ts} — SIGN${role}${ip}`
    }

    // ================= FORMATADOR DE ACESSO (LEDGER) =================
    function formatAccessEvent(e) {
      const ts = e.timestamp ? new Date(e.timestamp * 1000).toLocaleString('pt-BR') : ''
      const ip = e.meta?.ip ? ` — IP ${e.meta.ip}` : ''
      const uaRaw = e.meta?.user_agent ? String(e.meta.user_agent) : ''
      const ua = uaRaw ? ` — ${uaRaw.slice(0, 60)}${uaRaw.length > 60 ? '…' : ''}` : ''
      const action = (e.meta?.action || e.action || '').toString()
      const a = action || (e.type || e.event || '')
      return `• ${ts} — ${a}${ip}${ua}`
    }

    // ================= FORMATADOR DE TIMELINE =================
    function formatTimelineEvent(e) {

      if (!e) return ""

      const date = e.timestamp
        ? new Date(e.timestamp * 1000).toLocaleString("pt-BR")
        : ""

      const et = (e.type || e.event || "");

      if (et === "UPLOAD") {
        return `
      📦 Upload — ${e.data?.filename || "arquivo"}<br>
      <span class="muted">
        dono: ${e.data?.owner || e.data?.wallet || "desconhecido"}<br>
        data: ${date}
      </span>
    `
      }

      if (et === "MATERIALIZE" || et === "MATERIALIZED") {
        return `
      👁 Documento visualizado<br>
      <span class="muted">data: ${date}</span>
    `
      }

      if (et === "SIGN") {
        return `
      ✍ Documento assinado<br>
      <span class="muted">data: ${date}</span>
    `
      }

      if (et === "CONTRACT_SEALED") {
        return `
      🔒 Contrato selado<br>
      <span class="muted">data: ${date}</span>
    `
      }

      return `✔ ${et}`
    }

    function showTab(name) {
      // troca o conteúdo
      document.querySelectorAll('[data-tab]').forEach(el => {
        el.style.display = "none"
      })

      document.querySelectorAll('[data-tab="' + name + '"]').forEach(el => {
        el.style.display = "block"
      })

      // estado visual do menu
      document.querySelectorAll('[data-tabbtn]').forEach(btn => {
        const t = btn.getAttribute('data-tabbtn')
        if (t === name) btn.classList.add('active')
        else btn.classList.remove('active')
      })

      if (name === "explorer") {
        loadExplorerBlocks()
        loadExplorerStats()
        loadScanEventFeed()
      }

      if (name === "market") {
        loadMarketListings()
      }

      if (name === "contracts") {
        loadContracts().catch(() => { })
      }

      if (name === "node") {
        loadNodeDashboard()
      }

      if (name === "chat") {
        chatRefreshCount()
      }

      if (name === "files") {
        if (carteiraAberta()) listBids().catch(() => {})
      }
    }

    // ================= EXPLORER =================

    async function explorerContract() {
      try {
        setErr('')
        const fp = (document.getElementById("expFingerprint").value || '').trim()
        const bid = (document.getElementById("expBid").value || '').trim()
        if (!fp || !bid) throw new Error('Informe a identificação e o número do documento.')

        const j = await getJson(`/contract/proof?fingerprint=${encodeURIComponent(fp)}&bid=${encodeURIComponent(bid)}`)

        document.getElementById("explorerContractOut").textContent =
          JSON.stringify(j, null, 2)
      } catch (e) {
        setErr(friendlyError(e))
      }
    }

    let _explorerOffset = 0
    const _EXPLORER_PAGE = 12

    async function loadExplorerBlocks(append = false) {
      try {
        if (!append) _explorerOffset = 0

        const j = await getJson(`/chain/blocks?limit=${_EXPLORER_PAGE}&offset=${_explorerOffset}`)

        const el = document.getElementById("explorerBlocks")
        if (!el) return

        if (!append) el.innerHTML = ""

        const blocks = j.blocks || []
        if (!blocks.length) {
          if (!append) el.innerHTML = '<div class="muted">Nenhum bloco encontrado.</div>'
          return
        }

        const total = j.total || 0
        _explorerOffset += blocks.length

        blocks.forEach(b => {
          const div = document.createElement("div")
          div.className = "block-card"

          const time = b.timestamp ? new Date(b.timestamp * 1000).toLocaleTimeString() : '-'
          const idx = (b.index ?? b.height ?? '-')
          const h = (b.hash || b.block_hash || '').slice(0, 12)
          const legado = (b.path || '').endsWith('.json') ? ' [legado]' : ''

          div.innerHTML = `
        <div style="font-weight:600; color:#fff;">Bloco #${idx}${legado}</div>
        <div class="muted" style="font-size:11px; margin:4px 0;">${h}...</div>
        <div style="font-size:12px;">${b.events_count ?? (b.events ? b.events.length : 0)} eventos • ${time}</div>
      `

          div.onclick = () => explorerBlock(b.path)

          el.appendChild(div)
        })

        // Remove botão anterior se existir
        const oldBtn = document.getElementById('explorerLoadMore')
        if (oldBtn) oldBtn.remove()

        if (_explorerOffset < total) {
          const btn = document.createElement('button')
          btn.id = 'explorerLoadMore'
          btn.className = 'btn-ghost'
          btn.style.marginTop = '10px'
          btn.textContent = `Carregar mais (${total - _explorerOffset} restantes)`
          btn.onclick = () => loadExplorerBlocks(true)
          el.after(btn)
        }
      } catch (e) {
        setErr(friendlyError(e))
      }
    }

    // ================= ENCONTRA BLOCO PELO MERKLE =================
    async function findBlockByMerkle(merkleRoot) {

      try {
        const j = await getJson("/chain/blocks?limit=200")

        if (!j.blocks) return null

        const block = j.blocks.find(b =>
          b.merkle_root === merkleRoot
        )

        return block || null

      } catch {
        return null
      }
    }

    async function explorerBlock(path) {
      try {
        const j = await getJson(`/chain/block?path=${encodeURIComponent(path)}`)
        const el = document.getElementById('scanBlockDetail')
        if (!el) return
        const idx = j.index ?? j.height ?? '—'
        const hash = (j.hash || j.block_hash || '').slice(0, 32)
        const ts = _fmtTs(j.timestamp)
        const evCount = j.events_count ?? (j.events ? j.events.length : 0)
        const merkle = (j.merkle_root || '').slice(0, 24)
        const evRows = (j.events || []).slice(0, 30).map(ev => {
          const type = ev.event_type || ev.type || ev.event || 'UNKNOWN'
          const addr = ev.address || ev.sender || ev.fingerprint || ''
          return `<div class="event-row">${evBadge(type)}<span class="ev-addr">${_shortAddr(addr)}</span><span class="ev-time">${_fmtTs(ev.timestamp)}</span></div>`
        }).join('')
        el.style.display = ''
        el.innerHTML = `
          <div class="address-card">
            <div class="addr-title">Bloco #${idx}</div>
            <div class="chain-stat-row"><span class="csr-label">Hash</span><span class="csr-value">${hash}…</span></div>
            <div class="chain-stat-row"><span class="csr-label">Merkle Root</span><span class="csr-value">${merkle || '—'}${merkle ? '…' : ''}</span></div>
            <div class="chain-stat-row"><span class="csr-label">Horário</span><span class="csr-value">${ts}</span></div>
            <div class="chain-stat-row"><span class="csr-label">Eventos</span><span class="csr-value">${evCount}</span></div>
          </div>
          ${evRows ? `<div class="scan-section"><h4>Eventos do Bloco</h4><div class="box" style="padding:4px 8px;">${evRows}</div></div>` : ''}
        `
        showToast("Bloco #" + idx + " carregado")
      } catch (e) {
        setErr("Erro ao carregar bloco: " + e.message)
      }
    }
    function evBadge(type) {
      const t = (type || 'UNKNOWN').toUpperCase()
      const cls = ['UPLOAD', 'MATERIALIZE', 'SIGN', 'TOKEN_MINT', 'CONTRACT_CREATED', 'CONTRACT_SEALED',
        'DOCUMENT_ACCESS', 'DUPLICATE_DETECTED', 'DUPLICATE_DECISION', 'DOCUMENT_REGISTERED'].includes(t)
        ? `ev-${t}` : 'ev-default'
      return `<span class="ev-badge ${cls}">${t}</span>`
    }

    async function loadExplorerStats() {
      const el = document.getElementById('explorerStats')
      if (!el) return
      try {
        const s = await getJson('/ledger/stats')
        const types = Object.entries(s.event_types || {})
          .map(([k, v]) => evBadge(k) + ` <span class="muted" style="font-size:11px;">${v}</span>`)
          .join('  ')
        el.innerHTML = `
          <div class="stats-grid" style="margin-bottom:10px;">
            <div class="stat-card c-purple">
              <div class="stat-value">${s.total_blocks}</div>
              <div class="stat-label">Blocos</div>
            </div>
            <div class="stat-card c-green">
              <div class="stat-value">${s.total_events}</div>
              <div class="stat-label">Eventos</div>
            </div>
            <div class="stat-card c-blue">
              <div class="stat-value">${s.unique_addresses}</div>
              <div class="stat-label">Endereços</div>
            </div>
            <div class="stat-card c-amber">
              <div class="stat-value">${s.pending_events}</div>
              <div class="stat-label">Mempool</div>
            </div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">${types}</div>
          <div class="muted" style="margin-top:8px;font-size:11px;">
            Head #${s.head_index} — <code style="display:inline;padding:1px 5px;">${(s.head_hash || '').slice(0, 24)}…</code>
          </div>
        `
      } catch (e) { el.innerHTML = '<span class="muted">Stats indisponíveis.</span>' }
    }

    // ================= CAPSULASCAN =================

    function scanTab(name) {
      document.querySelectorAll('[data-scan-tab]').forEach(el => el.style.display = 'none')
      document.querySelectorAll('.scan-tab-btn').forEach(btn => btn.classList.remove('active'))
      const el = document.querySelector(`[data-scan-tab="${name}"]`)
      if (el) el.style.display = ''
      const btn = document.querySelector(`[data-scan="${name}"]`)
      if (btn) btn.classList.add('active')
      if (name === 'token') loadScanToken()
      if (name === 'nodes') loadScanNodes()
      if (name === 'chain') { loadScanChainStats(); loadScanMempool() }
    }

    function _shortAddr(addr) {
      if (!addr) return '—'
      const s = String(addr)
      if (s.length <= 16) return s
      return s.slice(0, 8) + '…' + s.slice(-6)
    }

    function _fmtTs(ts) {
      if (!ts) return '—'
      try {
        const d = new Date(typeof ts === 'number' ? ts * 1000 : ts)
        return d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
      } catch { return '—' }
    }

    async function loadScanEventFeed() {
      const el = document.getElementById('scanEventFeed')
      if (!el) return
      const filter = (document.getElementById('scanEventFilter')?.value || '').trim()
      const url = filter
        ? `/events/feed?event_type=${encodeURIComponent(filter)}&limit=30`
        : `/events/feed?limit=30`
      try {
        el.innerHTML = '<div class="muted" style="font-size:12px; padding:6px 0;">Carregando…</div>'
        const j = await getJson(url)
        const events = j.events || j.feed || j || []
        if (!Array.isArray(events) || !events.length) {
          el.innerHTML = '<div class="muted" style="font-size:12px; padding:6px 0;">Nenhum evento recente.</div>'
          return
        }
        el.innerHTML = events.map(ev => {
          const type = ev.event_type || ev.type || ev.event || 'UNKNOWN'
          const addr = ev.address || ev.sender || ev.fingerprint || ''
          const ts = ev.timestamp || ev.created_at || ''
          return `<div class="event-row">
            ${evBadge(type)}
            <span class="ev-addr" title="${addr}">${_shortAddr(addr)}</span>
            <span class="ev-time">${_fmtTs(ts)}</span>
          </div>`
        }).join('')
      } catch (e) {
        el.innerHTML = '<span class="muted" style="font-size:12px;">Feed indisponível.</span>'
      }
    }

    async function doScanSearch() {
      const raw = (document.getElementById('scanSearchInput')?.value || '').trim()
      const el = document.getElementById('scanSearchResult')
      if (!el || !raw) return
      el.innerHTML = '<div class="muted" style="font-size:12px; padding:6px 0;">Buscando…</div>'

      try {
        // Detecta tipo
        const isBlock = /^\d+$/.test(raw)
        const isHash = /^[0-9a-fA-F]{64}$/.test(raw)
        const isAddr = raw.toUpperCase().startsWith('CAPS')
        const isLegal = raw.toUpperCase().startsWith('LEGAL_')

        if (isLegal) {
          const j = await getJson(`/legal_contract/${encodeURIComponent(raw)}`)
          el.innerHTML = _renderLegalContractResult(j, raw)
          return
        }

        if (isBlock) {
          const j = await getJson(`/chain/block?index=${encodeURIComponent(raw)}`)
          el.innerHTML = _renderBlockResult(j, raw)
          return
        }

        if (isHash) {
          const j = await getJson(`/registry/file?file_hash=${encodeURIComponent(raw)}`)
          el.innerHTML = _renderFileResult(j, raw)
          return
        }

        if (isAddr) {
          const [bal, evts] = await Promise.allSettled([
            getJson(`/token/balance?address=${encodeURIComponent(raw)}`),
            getJson(`/events/by_wallet?fingerprint=${encodeURIComponent(raw)}&limit=20`)
          ])
          el.innerHTML = _renderAddressResult(raw,
            bal.status === 'fulfilled' ? bal.value : null,
            evts.status === 'fulfilled' ? evts.value : null)
          return
        }

        // Fallback: tenta fingerprint+BID split ou texto livre
        const parts = raw.split(/[\s,|]+/)
        if (parts.length >= 2) {
          const fp = parts[0], bid = parts[1]
          const j = await getJson(`/contract/proof?fingerprint=${encodeURIComponent(fp)}&bid=${encodeURIComponent(bid)}`)
          el.innerHTML = `<div class="box"><div class="card-title" style="font-size:13px;">Prova de Registro</div>
            <pre style="font-size:11px; white-space:pre-wrap; word-break:break-all; margin-top:8px;">${JSON.stringify(j, null, 2)}</pre></div>`
        } else {
          el.innerHTML = '<div class="muted" style="font-size:12px; padding:6px 0;">Formato não reconhecido. Use endereço CAPS…, hash de 64 chars, número de bloco, ou fingerprint + BID.</div>'
        }
      } catch (e) {
        el.innerHTML = `<div class="muted" style="font-size:12px;">Nenhum resultado encontrado para <code>${raw}</code>.</div>`
      }
    }

    function _renderBlockResult(j, idx) {
      if (!j || j.error) return `<div class="muted" style="font-size:12px;">Bloco #${idx} não encontrado.</div>`
      const hash = (j.hash || j.block_hash || '').slice(0, 32)
      const ts = _fmtTs(j.timestamp)
      const evCount = j.events_count ?? (j.events ? j.events.length : 0)
      let evRows = ''
      if (j.events && j.events.length) {
        evRows = j.events.slice(0, 20).map(ev => {
          const type = ev.event_type || ev.type || ev.event || 'UNKNOWN'
          const addr = ev.address || ev.sender || ev.fingerprint || ''
          return `<div class="event-row">${evBadge(type)}<span class="ev-addr">${_shortAddr(addr)}</span><span class="ev-time">${_fmtTs(ev.timestamp)}</span></div>`
        }).join('')
      }
      return `<div class="address-card">
        <div class="addr-title">Bloco #${idx}</div>
        <div class="chain-stat-row"><span class="csr-label">Hash</span><span class="csr-value">${hash}…</span></div>
        <div class="chain-stat-row"><span class="csr-label">Horário</span><span class="csr-value">${ts}</span></div>
        <div class="chain-stat-row"><span class="csr-label">Eventos</span><span class="csr-value">${evCount}</span></div>
      </div>${evRows ? `<div class="scan-section"><h4>Eventos do Bloco</h4>${evRows}</div>` : ''}`
    }

    function _renderFileResult(j, hash) {
      if (!j || j.error || j.detail) return `<div class="muted" style="font-size:12px;">Hash não encontrado no registro.</div>`
      return `<div class="address-card">
        <div class="addr-title">Registro de Arquivo</div>
        <div class="chain-stat-row"><span class="csr-label">Hash</span><span class="csr-value">${hash.slice(0,24)}…</span></div>
        <div class="chain-stat-row"><span class="csr-label">Fingerprint</span><span class="csr-value">${j.fingerprint || j.owner || '—'}</span></div>
        <div class="chain-stat-row"><span class="csr-label">BID</span><span class="csr-value">${j.bid ?? '—'}</span></div>
        <div class="chain-stat-row"><span class="csr-label">Bloco</span><span class="csr-value">#${j.block_index ?? j.block ?? '—'}</span></div>
        <div class="chain-stat-row"><span class="csr-label">Data</span><span class="csr-value">${_fmtTs(j.timestamp)}</span></div>
      </div>`
    }

    function _renderAddressResult(addr, bal, evts) {
      const balance = bal ? (bal.balance ?? bal.amount ?? '—') : '—'
      const symbol = bal ? (bal.symbol || 'CEDU') : 'CEDU'
      const events = evts ? (evts.events || evts || []) : []
      const evRows = Array.isArray(events) ? events.slice(0, 20).map(ev => {
        const type = ev.event_type || ev.type || ev.event || 'UNKNOWN'
        const other = ev.to || ev.from || ev.address || ''
        return `<div class="event-row">${evBadge(type)}<span class="ev-addr">${_shortAddr(other || addr)}</span><span class="ev-time">${_fmtTs(ev.timestamp)}</span></div>`
      }).join('') : ''
      return `<div class="address-card">
        <div class="addr-title">Endereço</div>
        <div class="addr-value" style="margin-bottom:12px;">${addr}</div>
        <div class="chain-stat-row"><span class="csr-label">Saldo</span><span class="csr-value" style="color:var(--green); font-size:14px;">${balance} ${symbol}</span></div>
      </div>${evRows ? `<div class="scan-section"><h4>Histórico de Eventos</h4>${evRows}</div>` : '<div class="muted" style="font-size:12px;">Nenhum evento encontrado.</div>'}`
    }

    async function loadScanToken() {
      const el = document.getElementById('scanTokenStats')
      if (!el) return
      el.innerHTML = '<div class="muted" style="font-size:12px; padding:6px 0;">Carregando…</div>'
      try {
        const [supply, pools] = await Promise.allSettled([
          getJson('/token/supply'),
          getJson('/token/pools')
        ])
        const s = supply.status === 'fulfilled' ? supply.value : {}
        const p = pools.status === 'fulfilled' ? pools.value : {}
        const poolRows = Object.entries(p.pools || p || {}).filter(([k]) => k !== 'total').map(([name, val]) =>
          `<div class="chain-stat-row"><span class="csr-label">${name}</span><span class="csr-value">${val} ${s.symbol || 'CEDU'}</span></div>`
        ).join('')
        el.innerHTML = `
          <div class="stats-grid" style="margin-bottom:14px;">
            <div class="stat-card c-purple">
              <div class="stat-value">${s.total_supply ?? s.total ?? '—'}</div>
              <div class="stat-label">Supply Total</div>
            </div>
            <div class="stat-card c-green">
              <div class="stat-value">${s.circulating_supply ?? s.circulating ?? '—'}</div>
              <div class="stat-label">Em Circulação</div>
            </div>
            <div class="stat-card c-blue">
              <div class="stat-value">${s.total_burned ?? s.burned ?? '—'}</div>
              <div class="stat-label">Queimados</div>
            </div>
            <div class="stat-card c-amber">
              <div class="stat-value">${s.total_minted ?? s.minted ?? '—'}</div>
              <div class="stat-label">Mintados</div>
            </div>
          </div>
          ${poolRows ? `<div class="scan-section"><h4>Pools</h4><div class="box" style="padding:8px 12px;">${poolRows}</div></div>` : ''}
        `
      } catch (e) {
        el.innerHTML = '<span class="muted" style="font-size:12px;">Dados do token indisponíveis.</span>'
      }
    }

    async function loadScanNodes() {
      const el = document.getElementById('scanNodesList')
      if (!el) return
      el.innerHTML = '<div class="muted" style="font-size:12px; padding:6px 0;">Carregando…</div>'
      try {
        const j = await getJson('/nodes')
        const nodes = j.nodes || j.peers || j || []
        if (!Array.isArray(nodes) || !nodes.length) {
          el.innerHTML = '<div class="muted" style="font-size:12px; padding:6px 0;">Nenhum node encontrado.</div>'
          return
        }
        const rows = nodes.map(n => {
          const id = _shortAddr(n.node_id || n.id || n.address || n.peer_id || '')
          const storage = n.storage_used || n.storage || '—'
          const status = n.status || (n.online ? 'online' : 'offline')
          const beat = _fmtTs(n.last_heartbeat || n.last_seen || n.updated_at || '')
          const cls = status === 'online' ? 'node-online' : 'node-offline'
          return `<div class="node-row">
            <span style="font-family:monospace; font-size:11px; color:var(--accent);">${id}</span>
            <span class="muted" style="font-size:11px;">${storage}</span>
            <span class="${cls}">● ${status}</span>
            <span class="muted" style="font-size:10px;">${beat}</span>
          </div>`
        }).join('')
        el.innerHTML = `<div class="box" style="padding:4px 8px;">${rows}</div>`
      } catch (e) {
        el.innerHTML = '<span class="muted" style="font-size:12px;">Lista de nodes indisponível.</span>'
      }
    }

    async function loadScanChainStats() {
      const el = document.getElementById('scanChainStats')
      if (!el) return
      try {
        const [status, stats] = await Promise.allSettled([
          getJson('/ledger/status'),
          getJson('/ledger/stats')
        ])
        const st = status.status === 'fulfilled' ? status.value : {}
        const s = stats.status === 'fulfilled' ? stats.value : {}
        const headHash = st.head_hash || s.head_hash || ''
        const headIdx = st.head_index ?? s.head_index ?? '—'
        const totalBlocks = st.total_blocks ?? s.total_blocks ?? '—'
        const totalEvents = st.total_events ?? s.total_events ?? '—'
        const interval = st.mine_interval || st.block_interval || s.mine_interval || '—'
        const nextTick = _fmtTs(st.next_block_at || st.next_tick || '')
        el.innerHTML = `
          <div class="box" style="padding:8px 14px;">
            <div class="chain-stat-row"><span class="csr-label">Head</span><span class="csr-value">#${headIdx} — ${headHash.slice(0, 24)}${headHash.length > 24 ? '…' : ''}</span></div>
            <div class="chain-stat-row"><span class="csr-label">Blocos confirmados</span><span class="csr-value">${totalBlocks}</span></div>
            <div class="chain-stat-row"><span class="csr-label">Eventos totais</span><span class="csr-value">${totalEvents}</span></div>
            <div class="chain-stat-row"><span class="csr-label">Intervalo de mineração</span><span class="csr-value">${interval}s</span></div>
            <div class="chain-stat-row"><span class="csr-label">Próximo bloco</span><span class="csr-value">${nextTick || '—'}</span></div>
          </div>
        `
      } catch (e) {
        el.innerHTML = '<span class="muted" style="font-size:12px;">Status da cadeia indisponível.</span>'
      }
    }

    async function loadScanMempool() {
      const el = document.getElementById('scanMempoolFeed')
      if (!el) return
      el.innerHTML = '<div class="muted" style="font-size:12px; padding:6px 0;">Carregando…</div>'
      try {
        const j = await getJson('/ledger/pending')
        const events = j.pending || j.events || j || []
        const count = Array.isArray(events) ? events.length : (j.count ?? 0)
        if (!Array.isArray(events) || !events.length) {
          el.innerHTML = '<div class="muted" style="font-size:12px; padding:6px 0;">Mempool vazia — nenhum evento aguardando.</div>'
          return
        }
        const rows = events.slice(0, 50).map(ev => {
          const type = ev.event_type || ev.type || ev.event || 'UNKNOWN'
          const addr = ev.address || ev.sender || ev.fingerprint || ''
          const ts = ev.timestamp || ev.created_at || ''
          return `<div class="event-row">${evBadge(type)}<span class="ev-addr">${_shortAddr(addr)}</span><span class="ev-time">${_fmtTs(ts)}</span></div>`
        }).join('')
        el.innerHTML = `<div class="muted" style="font-size:11px; margin-bottom:8px;">${count} evento(s) aguardando próximo bloco</div><div class="box" style="padding:4px 8px;">${rows}</div>`
      } catch (e) {
        el.innerHTML = '<span class="muted" style="font-size:12px;">Mempool indisponível.</span>'
      }
    }

    async function doValidateChain() {
      const el = document.getElementById('scanValidateResult')
      if (!el) return
      el.innerHTML = '<div class="muted" style="font-size:12px; padding:6px 0;">🔐 Validando cadeia…</div>'
      try {
        const j = await getJson('/ledger/validate')
        const ok = j.valid === true || j.status === 'ok' || j.integrity === true || j.result === 'valid'
        const icon = ok ? '✅' : '❌'
        const color = ok ? 'var(--green)' : 'var(--danger)'
        const msg = j.message || j.detail || (ok ? 'Cadeia íntegra. Todos os hashes conferem.' : 'Falha de integridade detectada.')
        el.innerHTML = `<div class="box" style="padding:12px 16px; border-color:${color}40; background:${color}10;">
          <div style="font-weight:600; color:${color}; font-size:14px;">${icon} ${ok ? 'Cadeia Válida' : 'Integridade Comprometida'}</div>
          <div class="muted" style="margin-top:6px; font-size:12px;">${msg}</div>
          ${j.blocks_checked ? `<div class="muted" style="font-size:11px; margin-top:4px;">${j.blocks_checked} blocos verificados</div>` : ''}
        </div>`
      } catch (e) {
        el.innerHTML = '<div class="muted" style="font-size:12px;">Validação indisponível.</div>'
      }
    }

    // ================= CASES =================

    async function searchCase() {
      try {
        setErr('')
        const raw = (document.getElementById("caseIdInput").value || '').trim()
        if (!raw) throw new Error('Informe um Case ID ou texto de busca')

        // Se for número ou formato CASE-N → busca por case_id; senão busca por texto livre
        const m = raw.match(/^\d+$/) || raw.match(/^case-\d+$/i)
        const id = m
          ? (raw.match(/(\d+)/)[1] && `CASE-${parseInt(raw.match(/(\d+)/)[1], 10)}`)
          : null

        const url = id
          ? `/cases/search?case_id=${encodeURIComponent(id)}`
          : `/cases/search?q=${encodeURIComponent(raw)}`

        const j = await getJson(url)

        // Busca por texto livre retorna lista
        if (j.results) {
          const el = document.getElementById("caseResult")
          if (!j.results.length) {
            el.innerHTML = `<div class="muted">Nenhum resultado para "${raw}".</div>`
          } else {
            el.innerHTML = `<div class="muted">${j.total} resultado(s):</div>` +
              j.results.map(r => `<div style="margin:6px 0;padding:8px;background:rgba(255,255,255,0.04);border-radius:6px;">
                <strong>${r.case_id}</strong><br>
                <pre style="font-size:0.75em;margin:4px 0;white-space:pre-wrap;">${JSON.stringify(r.data, null, 2)}</pre>
              </div>`).join('')
          }
          return
        }

        if (j2.detail) {
          document.getElementById("caseResult").innerHTML =
            `<div class="muted">❌ ${j2.detail}</div>`
          return
        }

        const data = j2.data

        /* status automático */
        const statusBadge = getCaseStatusBadge(data)

        /* fingerprint normalizado (fonte: participants do index/cache) */
        const rawFp = Object.keys(data.participants || {})[0] || ""
        const fp = normalizeFingerprint(rawFp)

        /* buscar prova real no ledger */
        let proofHTML = "<div class='muted'>carregando prova...</div>"

        try {

          const bid = data.bids[0]

          // pega prova + eventos do ledger
          const pj = await getJson(`/contract/proof?fingerprint=${encodeURIComponent(fp)}&bid=${encodeURIComponent(bid)}`)

          let blockHeight = "-"
          let blockHash = "-"
          let merkleRoot = pj.document?.merkle_root || "-"
          let fileHash = pj.document?.file_hash || "-"

          // tenta descobrir bloco automaticamente pela merkle
          if (merkleRoot !== "-") {
            const block = await findBlockByMerkle(merkleRoot)

            if (block) {
              blockHeight = block.index ?? block.height ?? "-"
              blockHash = block.hash?.slice(0, 20) || "-"
            }
          }

          // tenta descobrir bloco nos eventos
          if (pj.ledger_events && pj.ledger_events.length) {
            const ev = pj.ledger_events[0]

            blockHeight = ev.block_height ?? "-"
            blockHash = ev.block_hash?.slice(0, 20) || "-"
          }

          proofHTML = `
      <div class="muted">

        ✔ Documento registrado<br>

        <b>Arquivo hash:</b><br>
        <code>${fileHash.slice(0, 32)}</code><br>

        <b>Merkle root:</b><br>
        <code>${merkleRoot.slice(0, 32)}</code><br>

        <b>Bloco:</b><br>
        <code>${blockHeight}</code><br>

        <b>Hash bloco:</b><br>
        <code>${blockHash}</code>

      </div>
    `

        } catch { }

        /* participantes */
        let participants = ""
        for (const addr in data.participants) {
          participants += `
      <div>
        ${addr}<br>
        <span class="stars">⭐⭐⭐⭐☆</span>
      </div>`
        }

        // assinaturas (ledger)
        let signHTML = "<div class='muted'>carregando...</div>"

        // histórico de acesso (ledger)
        let accessHTML = "<div class='muted'>carregando...</div>"

        // carregar timeline real do primeiro BID
        let timelineHTML = "<div class='timeline'>carregando...</div>"

        if (data.bids && data.bids.length) {
          try {
            const tj = await getJson(`/events/by_bid?fingerprint=${encodeURIComponent(fp)}&bid=${encodeURIComponent(data.bids[0])}&limit=500`)

            // Acesso (ledger)
            try {
              const evs = tj.events || []
              const signs = evs.filter(e => (e.type || e.event) === "SIGN")
              signHTML = signs.length
                ? `<div class="muted"><pre style="margin:0;">${signs.map(formatSignatureEvent).join("\n")}</pre></div>`
                : `<div class="muted">Nenhuma assinatura registrada (ainda).</div>`

              const accessAll = evs.filter(e => (e.type || e.event) === "DOCUMENT_ACCESS")
              const wanted = (document.getElementById("accessFilter")?.value || "all")
              const access = wanted === "all" ? accessAll : accessAll.filter(e => String(e.meta?.action || "").toLowerCase() === wanted)
              accessHTML = access.length
                ? `<div class="muted"><pre style="margin:0;">${access.map(formatAccessEvent).join("\n")}</pre></div>`
                : `<div class="muted">Nenhum acesso registrado (ainda).</div>`
            } catch { }

            const seenUploads = new Set()

            timelineHTML = `
        <div class="timeline">
          ${tj.events
                .filter(e => {

                  // remove uploads duplicados pelo nome do arquivo
                  const et = (e.type || e.event || "");

                  if (et === "UPLOAD") {
                    const name = e.data?.filename || "unknown"

                    if (seenUploads.has(name))
                      return false

                    seenUploads.add(name)
                  }

                  return true
                })
                .map(e => `
              <div class="timeline-item">
                ${formatTimelineEvent(e)}
              </div>
            `)
                .join("")}
        </div>
      `
          } catch { }
        }

        // ================= STATUS DA REDE =================
        let networkHTML = "<div class='muted'>carregando rede...</div>"

        try {
          const nj = await getJson('/ledger/status')

          networkHTML = `
      <div class="muted">
        ✔ Registrado na cápsula<br>
        ✔ Disponível na rede<br>
        ✔ Nós ativos: ${nj.total_nodes || 1}<br>
        ✔ Blocos: ${nj.total_blocks || 0}
      </div>
    `
        } catch { }

        document.getElementById("caseResult").innerHTML = `
    <div class="case-card">

      <div class="case-header">
        <h3>📁 Processo ${j.case_id}</h3>
          ${statusBadge}
        </div>
      </div>

      <p><b>📄 Título:</b> ${data.case_title}</p>
      <p class="muted">📅 Registrado: ${data.created_at
            ? new Date(data.created_at * 1000).toLocaleString("pt-BR")
            : "—"
          }</p>
      <p class="muted">👁 Views: ${data.views || 0}</p>
      <p class="muted">Storage: ${data.storage_mode || "private"}</p>

      <h4>👥 Participantes</h4>
      ${participants}

      <h4 style="margin-top:12px;">📦 Timeline</h4>
      ${timelineHTML}

      <h4 style="margin-top:12px;">✍️ Assinaturas (ledger)</h4>
      ${signHTML}

      <h4 style="margin-top:12px;">👁 Histórico de acesso (ledger)</h4>
      <div class="muted" style="margin:6px 0 8px;">
        <label style="margin:0 0 6px;">Filtrar ação</label>
        <select id="accessFilter">
          <option value="all">Todas</option>
          <option value="preview">preview</option>
          <option value="materialize">materialize</option>
          <option value="public_download">public_download</option>
          <option value="sign">sign</option>
        </select>
      </div>
      ${accessHTML}

      <h4 style="margin-top:12px;">🌐 Status da rede</h4>
      ${networkHTML}

      <!-- rede: conteúdo fixo removido (usa networkHTML) -->

      <h4 style="margin-top:12px;">🔐 Prova criptográfica</h4>
      ${proofHTML}

    </div>
  `
      } catch (e) {
        setErr(friendlyError(e))
      }
    }

    async function openBlockFromProof(height) {
      try {
        // Não existe endpoint by-height no backend. Faz lookup client-side.
        const j = await getJson(`/chain/blocks?limit=500`);
        const b = (j.blocks || []).find(x => String(x.index ?? x.height) === String(height));
        if (!b) throw new Error('Bloco não encontrado');
        await explorerBlock(b.path);
        showTab('explorer');
        showToast('Bloco aberto');
      } catch (e) {
        setErr('Erro ao abrir bloco: ' + (e.message || e));
      }
    }


    async function searchCasesByAddress() {
      try {
        const addr = document.getElementById("caseAddressInput").value.trim()

        if (!addr) throw new Error("Informe address")

        const j = await getJson(`/cases/by-address?address=${encodeURIComponent(addr)}`)

        const container = document.getElementById("caseAddressResult")

        if (!j.cases || j.cases.length === 0) {
          container.innerHTML = `
        <div class="muted">Nenhum processo encontrado</div>
      `
          return
        }

        /* status da rede */
        let networkHTML = "<div class='muted'>carregando rede...</div>"

        try {
          const nj = await getJson('/ledger/status')

          networkHTML = `
        <div class="muted">
          ✔ Registrado na cápsula<br>
          ✔ Disponível na rede<br>
          ✔ Nós ativos: ${nj.total_nodes || 1}<br>
          ✔ Blocos: ${nj.total_blocks || 0}
        </div>
      `
        } catch { }


        let html = ""

        j.cases.forEach(c => {

          const data = c.data

          const statusBadge = getCaseStatusBadge(data)

          let participants = ""

          for (const addr in data.participants) {
            participants += `
          <div style="margin-bottom:6px;">
            👤 ${addr}
            <div class="stars">⭐⭐⭐⭐☆</div>
          </div>
        `
          }

          html += `
        <div class="case-card">

          <div class="case-header">
            <h3>📁 ${c.case_id}</h3>
            ${statusBadge}
          </div>

          <p><b>📄 Processo:</b> ${data.case_title}</p>

          <h4>👥 Participantes</h4>
          ${participants || "<div class='muted'>Nenhum participante</div>"}

          <h4 style="margin-top:12px;">🌐 Status da rede</h4>
          ${networkHTML}

          <div class="actions" style="margin-top:12px; justify-content:flex-start;">
            <button class="btn-mini btn-primary" data-open-case="${c.case_id}">Abrir detalhes</button>
          </div>

          <div class="muted" style="margin-top:10px;">Abra os detalhes para ver prova criptográfica, timeline, assinaturas e acessos.</div>

        </div>
      `
        })

        container.innerHTML = html

        container.querySelectorAll('button[data-open-case]').forEach(btn => {
          btn.addEventListener('click', () => {
            const caseId = btn.getAttribute('data-open-case') || ''
            try { document.getElementById('caseIdInput').value = caseId } catch { }
            showTab('cases')
            searchCase()
          })
        })

      } catch (e) {
        document.getElementById("caseAddressResult").textContent = friendlyError(e)
      }
    }

    // ============================================================
    // MARKET — sub-tabs (Listings / Feed)
    // ============================================================
    let _currentMarketSubtab = 'listings';

    async function switchMarketSubtab(mode, btn) {
      _currentMarketSubtab = mode;
      document.querySelectorAll('.market-subtab').forEach(b => b.classList.remove('active'));
      if (btn) btn.classList.add('active');
      if (mode === 'listings') {
        await loadMarketListings();
      } else {
        const sort = mode === 'feed-hot' ? 'hot' : mode === 'feed-new' ? 'new' : 'top';
        await loadFeed(sort);
      }
    }

    // ============================================================
    // LISTING CARDS — renderização card-based
    // ============================================================
    function _licenseBadge(license) {
      const map = {
        transfer: ['transfer', 'Transferência Total'],
        commercial: ['commercial', 'Comercial'],
        download: ['', 'Pode baixar'],
        view: ['', 'Visualização'],
      };
      const [cls, label] = map[license] || ['', license];
      return `<span class="lc-badge ${cls}">${label}</span>`;
    }

    function renderListingCards(items, container) {
      if (!items.length) {
        container.innerHTML = `
          <div class="empty-state" style="padding:40px;">
            <span class="empty-icon">🏪</span>
            <p>Nenhum arquivo listado no momento. Seja o primeiro a publicar!</p>
            <button onclick="showTab('files')" class="btn-ghost">Publicar Meu Primeiro Arquivo</button>
          </div>`;
        return;
      }
      container.innerHTML = `<div class="listing-cards">${items.map(it => {
        const social = it.social || {};
        const likes = social.likes || 0;
        const stars = social.stars || 0;
        const comments = social.comments_count || 0;
        const owner = it.current_owner || it.owner || '';
        const ownerShort = owner.length > 16 ? owner.slice(0, 8) + '…' + owner.slice(-6) : owner;
        const fh = it.file_hash || '';
        const fp = it.fingerprint || '';
        const bid = it.bid || 0;
        const score = it.activity_score !== undefined ? `<span class="muted" style="font-size:11px; margin-left:auto;">🔥${it.activity_score}</span>` : '';
        return `
        <div class="listing-card">
          <div class="lc-title" title="${it.filename || ''}">${it.filename || '(sem nome)'}</div>
          <div>
            <span class="muted" style="font-size:11px;">Dono: </span>
            <span class="lc-owner" onclick="openProfileModal('${owner}')" title="${owner}">${ownerShort || '-'}</span>
          </div>
          <div class="lc-price">${it.price || 0} <small style="font-size:12px;font-weight:400;">${it.currency || 'CEDUCOIN'}</small></div>
          <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
            ${_licenseBadge(it.license)}
            ${score}
          </div>
          <div class="lc-social">
            <button onclick="reactTo('${fh}', 'like', this)" title="Curtir">❤ ${likes}</button>
            <button onclick="reactTo('${fh}', 'star', this)" title="Favoritar">⭐ ${stars}</button>
            <button onclick="openCommentModal('${fh}', '${it.filename || ''}')">💬 ${comments}</button>
          </div>
          <div class="lc-actions">
            <button class="btn-mini btn-primary" onclick="openListing('${fp}', ${bid})">Acessar</button>
            <button class="btn-mini" onclick="navigator.clipboard.writeText('${fp}')" title="Copiar ID">📋</button>
          </div>
        </div>`;
      }).join('')}</div>`;
    }

    function openListing(fp, bid) {
      window.open(API + `/bid/public?fingerprint=${encodeURIComponent(fp)}&bid=${encodeURIComponent(bid)}`, '_blank', 'noopener');
    }

    // ============================================================
    // LOAD MARKET LISTINGS — sobrescreve a versão table antiga
    // ============================================================
    async function loadMarketListings() {
      const out = document.getElementById('marketOut');
      if (out) out.innerHTML = '<div class="muted">Carregando...</div>';
      try {
        const j = await getJson('/market/listings?limit=50');
        const items = j.listings || [];
        // Enriquecer com social + current_owner
        const enriched = await Promise.all(items.map(async it => {
          const fh = it.file_hash || '';
          try {
            const [soc, own] = await Promise.all([
              fh ? getJson(`/social/reactions?file_hash=${encodeURIComponent(fh)}`) : {},
              fh ? getJson(`/ownership/current?file_hash=${encodeURIComponent(fh)}`) : {},
            ]);
            const socialComments = fh ? await getJson(`/social/comments?file_hash=${encodeURIComponent(fh)}&limit=1`) : {};
            it.social = { likes: soc.like || 0, stars: soc.star || 0, comments_count: socialComments.comments_count || 0 };
            it.current_owner = own.current_owner || it.owner;
          } catch (_) { }
          return it;
        }));
        renderListingCards(enriched, out);
      } catch (e) {
        if (out) out.innerHTML = `<div class="muted">Erro: ${friendlyError(e)}</div>`;
      }
    }

    // ============================================================
    // FEED
    // ============================================================
    async function loadFeed(sort) {
      const out = document.getElementById('marketOut');
      if (out) out.innerHTML = '<div class="muted">Carregando feed...</div>';
      try {
        const j = await getJson(`/feed?limit=30&sort=${sort}`);
        renderListingCards(j.items || [], out);
      } catch (e) {
        if (out) out.innerHTML = `<div class="muted">Erro: ${friendlyError(e)}</div>`;
      }
    }

    // ============================================================
    // REAÇÕES
    // ============================================================
    async function reactTo(fileHash, type, btn) {
      if (!fileHash) return;
      const body = getBody({ file_hash: fileHash, reaction_type: type });
      if (!carteiraAberta()) { showToast('Ative uma carteira primeiro.'); return; }
      try {
        const r = await postJson('/social/react', body);
        if (r.duplicate) { showToast('Você já reagiu a este arquivo.'); return; }
        showToast(type === 'like' ? '❤ Curtido!' : '⭐ Favoritado!');
        // atualiza o contador no botão sem recarregar tudo
        if (btn) {
          const current = parseInt(btn.textContent.replace(/[^\d]/g, '')) || 0;
          btn.textContent = (type === 'like' ? '❤ ' : '⭐ ') + (current + 1);
        }
      } catch (e) { showToast(friendlyError(e)); }
    }

    // ============================================================
    // MODAL DE COMENTÁRIOS
    // ============================================================
    let _commentFileHash = '';

    function openCommentModal(fileHash, filename) {
      _commentFileHash = fileHash;
      document.getElementById('commentModalTitle').textContent = `💬 Comentários — ${filename || fileHash.slice(0, 10) + '…'}`;
      document.getElementById('commentModalOverlay').style.display = 'flex';
      document.getElementById('newCommentText').value = '';
      loadComments();
    }

    function closeCommentModal() {
      document.getElementById('commentModalOverlay').style.display = 'none';
      _commentFileHash = '';
    }

    async function loadComments() {
      const list = document.getElementById('commentsList');
      if (!list) return;
      list.innerHTML = '<div class="muted">Carregando...</div>';
      try {
        const j = await getJson(`/social/comments?file_hash=${encodeURIComponent(_commentFileHash)}&limit=50`);
        const comments = j.comments || [];
        if (!comments.length) {
          list.innerHTML = '<div class="muted" style="padding:14px 0;">Nenhum comentário ainda. Seja o primeiro!</div>';
          return;
        }
        list.innerHTML = comments.map(c => {
          const t = c.timestamp ? new Date(c.timestamp * 1000).toLocaleString('pt-BR') : '';
          const addrS = (c.author || '').length > 16 ? (c.author || '').slice(0, 8) + '…' + (c.author || '').slice(-6) : (c.author || '');
          return `<div class="comment-item">
            <div class="comment-author">${addrS} · ${t}</div>
            <div class="comment-text">${escapeHtml(c.text)}</div>
          </div>`;
        }).join('');
      } catch (e) {
        list.innerHTML = `<div class="muted">Erro: ${friendlyError(e)}</div>`;
      }
    }

    async function submitComment() {
      const text = (document.getElementById('newCommentText').value || '').trim();
      if (!text) { showToast('Digite um comentário.'); return; }
      const body = getBody({ file_hash: _commentFileHash, text });
      if (!carteiraAberta()) { showToast('Ative uma carteira primeiro.'); return; }
      try {
        await postJson('/social/comment', body);
        document.getElementById('newCommentText').value = '';
        showToast('Comentário publicado!');
        await loadComments();
      } catch (e) { showToast(friendlyError(e)); }
    }

    // ============================================================
    // MODAL DE PERFIL
    // ============================================================
    async function openProfileModal(address) {
      if (!address) return;
      const overlay = document.getElementById('profileModalOverlay');
      overlay.style.display = 'flex';
      document.getElementById('profileModalContent').innerHTML = '<div class="muted">Carregando perfil...</div>';

      try {
        const p = await getJson(`/profile/${encodeURIComponent(address)}`);
        const profile = p.profile || {};
        const stats = p.stats || {};
        const addrShort = address.length > 20 ? address.slice(0, 10) + '…' + address.slice(-8) : address;

        // Verifica se é a própria wallet
        const myAddr = document.getElementById('addr') ? document.getElementById('addr').textContent : '';
        const isMe = myAddr && myAddr === address;

        const editSection = isMe ? `
          <div style="margin-top:16px; padding-top:16px; border-top:1px solid var(--border);">
            <h4 style="margin:0 0 10px;">Editar Perfil</h4>
            <div style="display:flex; flex-direction:column; gap:8px;">
              <input id="profileEditName" placeholder="Nome público" value="${escapeHtml(profile.name || '')}" />
              <textarea id="profileEditBio" placeholder="Bio (opcional)" style="height:60px; resize:vertical;">${escapeHtml(profile.bio || '')}</textarea>
              <button class="btn-primary" onclick="saveProfile()" style="align-self:flex-start;">Salvar Perfil</button>
            </div>
          </div>` : '';

        document.getElementById('profileModalContent').innerHTML = `
          <div>
            <div style="font-size:32px; margin-bottom:10px;">👤</div>
            <div style="font-weight:600; font-size:16px;">${escapeHtml(profile.name || 'Sem nome')}</div>
            <div class="muted" style="font-size:11px; margin:4px 0 8px;">${addrShort}</div>
            ${profile.bio ? `<div style="font-size:13px; color:var(--muted); margin-bottom:10px;">${escapeHtml(profile.bio)}</div>` : ''}
            <div style="display:flex; gap:16px; flex-wrap:wrap; margin-top:8px;">
              <div><div style="font-size:20px; font-weight:700;">${stats.total_uploads || 0}</div><div class="muted" style="font-size:11px;">Uploads</div></div>
              <div><div style="font-size:20px; font-weight:700;">${stats.total_likes_received || 0}</div><div class="muted" style="font-size:11px;">Curtidas recebidas</div></div>
              <div><div style="font-size:20px; font-weight:700;">${stats.total_sales || 0}</div><div class="muted" style="font-size:11px;">Vendas</div></div>
            </div>
            <div style="margin-top:12px; font-size:13px; color:var(--muted);">Arquivos: <b>${(p.owned_files || []).length}</b> em posse</div>
            ${editSection}
          </div>`;
      } catch (e) {
        document.getElementById('profileModalContent').innerHTML = `<div class="muted">Erro: ${friendlyError(e)}</div>`;
      }
    }

    function closeProfileModal() {
      document.getElementById('profileModalOverlay').style.display = 'none';
    }

    async function saveProfile() {
      const name = (document.getElementById('profileEditName').value || '').trim();
      const bio = (document.getElementById('profileEditBio').value || '').trim();
      const body = getBody({ name, bio });
      if (!carteiraAberta()) { showToast('Ative uma carteira primeiro.'); return; }
      try {
        await postJson('/profile/update', body);
        showToast('Perfil atualizado!');
        closeProfileModal();
      } catch (e) { showToast(friendlyError(e)); }
    }

    // Utilitário
    function escapeHtml(s) {
      return (s || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    // ===================================================================
    // MODAIS ECONÔMICOS — Airdrop / Node / Comprar CEDUCOIN
    // ===================================================================

    const _econIds = { airdrop: 'econModalAirdrop', node: 'econModalNode', buy: 'econModalBuy', sell: 'econModalSell' };

    function openEconModal(name) {
      const id = _econIds[name];
      if (!id) return;
      document.getElementById(id).style.display = 'block';
      document.body.style.overflow = 'hidden';
      if (name === 'airdrop') loadAirdropStats();
      if (name === 'buy') loadSupplyInfo();
      if (name === 'sell') loadSellCotacao();
    }

    function closeEconModal(name) {
      const id = _econIds[name];
      if (id) document.getElementById(id).style.display = 'none';
      document.body.style.overflow = '';
    }

    // Fecha qualquer modal econômico com Escape
    document.addEventListener('keydown', e => {
      if (e.key === 'Escape') Object.keys(_econIds).forEach(k => closeEconModal(k));
    });

    // ---------- AIRDROP ----------

    async function loadAirdropStats() {
      try {
        const r = await fetch(`${API}/token/airdrop/stats`);
        if (!r.ok) return;
        const d = await r.json();
        const pct = d.pool_total > 0 ? Math.round(d.pool_remaining / d.pool_total * 100) : 0;
        const el = document.getElementById('airdropPoolPct');
        if (el) el.textContent = d.pool_active ? pct + '%' : 'Esgotado';
        if (el) el.style.color = d.pool_active ? '#34d399' : '#f87171';
      } catch { }
    }

    async function doAirdrop() {
      const addr = (document.getElementById('airdropAddress').value || '').trim();
      const res = document.getElementById('airdropResult');
      if (!addr) { showRes(res, false, 'Informe o endereço da carteira (CAPS…)'); return; }
      res.style.display = 'none';
      try {
        const r = await fetch(`${API}/token/airdrop`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ address: addr })
        });
        const d = await r.json();
        if (!r.ok) { showRes(res, false, d.detail || 'Erro ao solicitar airdrop.'); return; }
        showRes(res, true,
          `✅ ${d.amount} CEDUCOIN de teste a caminho.\n` +
          `O saldo aparece em alguns segundos, quando o bloco fechar.` +
          (d.locked_for_days > 0 ? `\n🔒 O envio fica liberado em ${d.locked_for_days} dias.` : '')
        );
        loadAirdropStats();
      } catch (e) { showRes(res, false, 'Erro de conexão: ' + e.message); }
    }

    // ---------- NODE REGISTER ----------

    async function doNodeRegister() {
      const addr = (document.getElementById('nodeRegAddress').value || '').trim();
      const url = (document.getElementById('nodeRegUrl').value || '').trim();
      const storage = parseFloat(document.getElementById('nodeRegStorage').value) || 10;
      const version = (document.getElementById('nodeRegVersion').value || '0.1.0').trim();
      const res = document.getElementById('nodeRegResult');

      if (!addr) { showRes(res, false, 'Informe o endereço da carteira para receber recompensas.'); return; }
      if (!url) { showRes(res, false, 'Informe a URL pública do node (ex: http://1.2.3.4:8001).'); return; }

      // Gera um node_id baseado no endereço + url (determinístico)
      const node_id = 'node_' + btoa(addr + url).replace(/[^a-z0-9]/gi, '').slice(0, 24);

      res.style.display = 'none';
      try {
        const r = await fetch(`${API}/node/register`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ node_id, url, storage_gb: storage, version, address: addr })
        });
        const d = await r.json();
        if (!r.ok) { showRes(res, false, d.detail || 'Erro ao registrar node.'); return; }
        let msg = `✅ Node registrado com sucesso!\n\n📋 Node ID: ${d.node_id}\n💳 Carteira: ${d.address}`;
        if (d.node_bonus > 0)
          msg += `\n\n🎉 Bônus de operador: +${d.node_bonus} CEDUCOIN creditados!`;
        msg += `\n\n▶ Agora inicie o software capsula-node.py no seu servidor com o endereço ${addr}`;
        showRes(res, true, msg);
      } catch (e) { showRes(res, false, 'Erro de conexão: ' + e.message); }
    }

    // ---------- COMPRAR CEDUCOIN ----------

    let _currentOrderId = '';

    async function loadSupplyInfo() {
      try {
        const r = await fetch(`${API}/token/supply`);
        if (!r.ok) return;
        const d = await r.json();
        const pct = d.max_supply > 0 ? Math.round(d.remaining_mintable / d.max_supply * 100) : 0;
        const el = document.getElementById('buySupplyPct');
        if (el) el.textContent = pct + '%';
      } catch { }
    }

    function updateBuyTotal() {
      const amt = parseFloat(document.getElementById('buyAmount').value) || 0;
      const brl = (amt * 2).toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
      const el = document.getElementById('buyTotalBrl');
      if (el) el.textContent = brl;
    }

    function setBuyAmount(n) {
      const el = document.getElementById('buyAmount');
      if (el) { el.value = n; updateBuyTotal(); }
    }

    function switchPayTab(tab) {
      ['pix', 'btc'].forEach(t => {
        document.getElementById('payTab' + t.charAt(0).toUpperCase() + t.slice(1))?.classList.toggle('active', t === tab);
        document.getElementById('payPanel' + t.charAt(0).toUpperCase() + t.slice(1))?.classList.toggle('active', t === tab);
      });
    }

    async function doCreateOrder() {
      const addr = (document.getElementById('buyAddress').value || '').trim();
      const amt = parseFloat(document.getElementById('buyAmount').value) || 0;
      const res = document.getElementById('buyResult');
      if (!addr) { showRes(res, false, 'Informe o endereço da carteira que receberá os tokens.'); return; }
      if (amt <= 0) { showRes(res, false, 'Informe uma quantidade maior que zero.'); return; }
      res.style.display = 'none';
      try {
        const r = await fetch(`${API}/token/buy/create_order`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ address: addr, amount_cedu: amt })
        });
        const d = await r.json();
        if (!r.ok) { showRes(res, false, d.detail || 'Erro ao gerar ordem.'); return; }

        _currentOrderId = d.order_id;

        // Preenche o box de Pix
        document.getElementById('pixOrderId').textContent = d.order_id.slice(0, 8) + '…';
        document.getElementById('pixOrderBrl').textContent = 'R$ ' + parseFloat(d.amount_brl).toLocaleString('pt-BR', { minimumFractionDigits: 2 });
        document.getElementById('pixKeyDisplay').textContent = d.pix_key;
        const exp = new Date(d.expires_at * 1000);
        document.getElementById('pixOrderExp').textContent = exp.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
        document.getElementById('pixOrderBox').style.display = 'block';
        document.getElementById('pixOrderStatus').style.display = 'none';
      } catch (e) { showRes(res, false, 'Erro de conexão: ' + e.message); }
    }

    function copyPixKey() {
      const key = document.getElementById('pixKeyDisplay').textContent;
      if (key) {
        navigator.clipboard.writeText(key).then(() => showToast('Chave Pix copiada!')).catch(() => { });
      }
    }

    async function checkOrderStatus() {
      if (!_currentOrderId) return;
      const res = document.getElementById('pixOrderStatus');
      try {
        const r = await fetch(`${API}/token/buy/order/${_currentOrderId}`);
        const d = await r.json();
        if (!r.ok) { showRes(res, false, d.detail || 'Erro ao verificar.'); return; }
        const statusMap = {
          pending: '⏳ Aguardando pagamento…',
          paid: '✅ Pagamento confirmado! Tokens sendo creditados…',
          minted: '🎉 CEDUCOIN creditados na sua carteira!',
          expired: '❌ Ordem expirada. Gere uma nova.',
        };
        const ok = d.status === 'minted' || d.status === 'paid';
        showRes(res, ok, statusMap[d.status] || d.status);
      } catch (e) { showRes(res, false, 'Erro de conexão: ' + e.message); }
    }


    // ---------- VENDER CEDUCOIN (recompra em Pix) ----------

    let _sellCotacao = null;    // cotação carregada ao abrir o modal
    let _sellSaldo = 0;         // saldo CEDUCOIN da carteira logada
    let _sellOrderId = null;    // ordem em andamento

    function _sellAddress() {
      // endereço da carteira logada, sem exigir nova digitação da seed
      const a = (document.getElementById('addr')?.textContent || '').trim();
      return (a === '-' || a === '—') ? '' : a;
    }

    async function loadSellCotacao() {
      const res = document.getElementById('sellResult');
      if (res) res.style.display = 'none';
      try {
        const r = await fetch(`${API}/token/sell/cotacao`);
        const d = await r.json();
        if (!r.ok) return;
        _sellCotacao = d;

        document.getElementById('sellPriceBrl').textContent =
          'R$ ' + Number(d.preco_recompra_brl).toLocaleString('pt-BR', { minimumFractionDigits: 2 });
        document.getElementById('sellCaixa').textContent =
          'R$ ' + Number(d.caixa_disponivel_brl).toLocaleString('pt-BR', { minimumFractionDigits: 2 });

        // o spread não é escondido: quem vende recebe menos do que pagou
        const av = document.getElementById('sellSpreadAviso');
        if (av) {
          av.style.display = 'block';
          av.innerHTML =
            'A recompra é de <b>R$ ' + Number(d.preco_recompra_brl).toFixed(2) + '</b> por CEDUCOIN, ' +
            'enquanto a venda é de <b>R$ ' + Number(d.preco_compra_brl).toFixed(2) + '</b>. ' +
            'A diferença de R$ ' + Number(d.spread_brl).toFixed(2) + ' por moeda fica com a operação — ' +
            'comprar e vender na sequência dá prejuízo.<br>' +
            'Mínimo ' + d.minimo_cedu + ' / máximo ' + d.maximo_cedu + ' CEDUCOIN por ordem. ' +
            'O Pix é enviado manualmente pelo operador em até ' + d.prazo_pagamento_horas + 'h.';
        }
        if (!d.disponivel) {
          showRes(document.getElementById('sellResult'), false,
            'A recompra está indisponível no momento (caixa do dia esgotado ou Pix não configurado). Tente novamente mais tarde.');
        }
      } catch { }

      updateSellTotal();
      loadMinhasVendas();

      // saldo da carteira logada
      const addr = _sellAddress();
      const el = document.getElementById('sellSaldo');
      if (!addr) { if (el) el.textContent = 'entre primeiro'; return; }
      try {
        const r = await fetch(`${API}/token/balance?address=${encodeURIComponent(addr)}&token=CEDUCOIN`);
        const d = await r.json();
        _sellSaldo = Number(d.balance || 0);
        if (el) el.textContent = _sellSaldo.toLocaleString('pt-BR');
      } catch { if (el) el.textContent = '—'; }
    }

    function updateSellTotal() {
      const amt = parseFloat(document.getElementById('sellAmount')?.value) || 0;
      const preco = _sellCotacao ? Number(_sellCotacao.preco_recompra_brl) : 0;
      const el = document.getElementById('sellTotalBrl');
      if (el) el.textContent = (amt * preco).toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }

    function setSellAmount(n) {
      const el = document.getElementById('sellAmount');
      if (el) { el.value = n; updateSellTotal(); }
    }

    function setSellAmountMax() {
      // "tudo" respeita o teto por ordem e o caixa do dia — não adianta pedir mais
      let max = _sellSaldo;
      if (_sellCotacao) {
        max = Math.min(max, Number(_sellCotacao.maximo_cedu));
        const preco = Number(_sellCotacao.preco_recompra_brl) || 1;
        max = Math.min(max, Number(_sellCotacao.caixa_disponivel_brl) / preco);
      }
      setSellAmount(Math.floor(max * 100) / 100);
    }

    async function doCreateSellOrder() {
      const res = document.getElementById('sellResult');
      const amt = parseFloat(document.getElementById('sellAmount').value) || 0;
      const pix = (document.getElementById('sellPixKey').value || '').trim();
      if (amt <= 0) { showRes(res, false, 'Informe uma quantidade maior que zero.'); return; }
      if (!pix) { showRes(res, false, 'Informe a chave Pix que vai receber o dinheiro.'); return; }

      const brl = _sellCotacao ? (amt * Number(_sellCotacao.preco_recompra_brl)) : 0;
      const ok = confirm(
        'Vender ' + amt + ' CEDUCOIN por R$ ' + brl.toFixed(2) + '?\n\n' +
        'As moedas ficam TRAVADAS assim que a ordem for criada e você não poderá gastá-las.\n' +
        'O Pix cai na chave ' + pix + ' em até ' +
        (_sellCotacao ? _sellCotacao.prazo_pagamento_horas : 48) + 'h.\n' +
        'Se não cair no prazo, você cancela a ordem e as moedas voltam.');
      if (!ok) return;

      res.style.display = 'none';
      try {
        const r = await apiFetch(`${API}/token/sell/create_order`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(getBody({ amount_cedu: amt, pix_key: pix })),
          // as moedas ficam travadas na pool de recompra até a ordem fechar
          tx: { para: 'CAPS_POOL_SALE', valor: CapsulaChaves.paraMicro(amt), token: 'CEDUCOIN' },
        });
        const d = await r.json();
        if (!r.ok) { showRes(res, false, d.detail || 'Erro ao criar ordem de venda.'); return; }

        _sellOrderId = d.order_id;
        document.getElementById('sellOrderId').textContent = d.order_id.slice(0, 8) + '…';
        document.getElementById('sellOrderBrl').textContent =
          'R$ ' + Number(d.amount_brl).toLocaleString('pt-BR', { minimumFractionDigits: 2 });
        document.getElementById('sellOrderPrazo').textContent =
          new Date(d.prazo_pagamento * 1000).toLocaleString('pt-BR',
            { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
        document.getElementById('sellOrderBox').style.display = 'block';
        document.getElementById('sellOrderStatus').style.display = 'none';
        showRes(res, true, d.msg);
        loadSellCotacao();
      } catch (e) { showRes(res, false, 'Erro de conexão: ' + e.message); }
    }

    async function checkSellOrderStatus() {
      if (!_sellOrderId) return;
      const res = document.getElementById('sellOrderStatus');
      try {
        const r = await fetch(`${API}/token/sell/order/${_sellOrderId}`);
        const d = await r.json();
        if (!r.ok) { showRes(res, false, d.detail || 'Erro ao verificar.'); return; }
        const mapa = {
          aguardando_pagamento: '⏳ Aguardando o Pix do operador…',
          pago: '✅ Pix enviado!' + (d.comprovante ? ' Comprovante: ' + d.comprovante : ''),
          cancelada: '↩️ Ordem cancelada — as moedas voltaram para a sua carteira.',
        };
        showRes(res, d.status === 'pago', mapa[d.status] || d.status);
      } catch (e) { showRes(res, false, 'Erro de conexão: ' + e.message); }
    }

    async function cancelSellOrder() {
      if (!_sellOrderId) return;
      if (!confirm('Cancelar a ordem e recuperar os CEDUCOIN travados?\n\n' +
        'Só funciona depois que o prazo de pagamento vencer.')) return;
      const res = document.getElementById('sellOrderStatus');
      try {
        const r = await apiFetch(`${API}/token/sell/cancel`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(getBody({ order_id: _sellOrderId }))
        });
        const d = await r.json();
        if (!r.ok) { showRes(res, false, d.detail || 'Não foi possível cancelar.'); return; }
        showRes(res, true, d.msg + ' (' + d.devolvido_cedu + ' CEDUCOIN)');
        loadSellCotacao();
      } catch (e) { showRes(res, false, 'Erro de conexão: ' + e.message); }
    }

    async function loadMinhasVendas() {
      const box = document.getElementById('sellHistorico');
      if (!box) return;
      const addr = _sellAddress();
      if (!addr) { box.textContent = 'Entre com a sua carteira para ver as ordens.'; return; }
      try {
        const r = await fetch(`${API}/token/sell/orders?address=${encodeURIComponent(addr)}`);
        const d = await r.json();
        if (!d.orders || !d.orders.length) { box.textContent = 'Nenhuma ordem de venda ainda.'; return; }
        const cor = { pago: 'var(--green)', cancelada: '#f87171', aguardando_pagamento: '#f59e0b' };
        box.innerHTML = d.orders.slice(0, 10).map(o =>
          '<div style="display:flex;justify-content:space-between;gap:8px;padding:6px 0;border-bottom:1px solid var(--border);">' +
          '<code style="padding:1px 6px;">' + escapeHtml(o.order_id.slice(0, 8)) + '…</code>' +
          '<span>' + o.amount_cedu + ' CEDU → R$ ' + Number(o.amount_brl).toFixed(2) + '</span>' +
          '<b style="color:' + (cor[o.status] || 'var(--muted)') + ';">' + escapeHtml(o.status) + '</b>' +
          '</div>').join('');
      } catch { box.textContent = '—'; }
    }

    // ---------- helper ----------
    function showRes(el, ok, msg) {
      el.className = 'econ-result ' + (ok ? 'ok' : 'err');
      el.style.display = 'block';
      el.style.whiteSpace = 'pre-wrap';
      el.textContent = msg;
    }

    // Inicializa totais ao abrir
    updateBuyTotal();

    // ===================================================================
    // CHAT EFÊMERO E2EE — Mensagens entre carteiras
    // ===================================================================

    let _chatWs = null;         // WebSocket ativo
    let _chatAddress = null;    // endereço da carteira logada
    let _chatUnread = 0;        // contador de não lidas

    // ---- Registra pubkey + conecta WS logo após activate() ----
    const _origActivate = activate;
    activate = async function () {
      const j = await _origActivate.apply(this, arguments);
      _chatAddress = j.address;
      _chatCartaoPublicado = null;
      try { await chatPublicarCartao(); } catch (_) { }
      chatConnectWs(j.address);
      return j;
    };

    // Publica a chave de trancar da época de agora, com a prova de que é deste
    // endereço. A chave muda a cada época (7 dias): numa sessão que atravessa a
    // virada, a nova é publicada na primeira vez que o chat for usado.
    let _chatCartaoPublicado = null;
    async function chatPublicarCartao() {
      const marca = _chatAddress + ':' + CapsulaChaves.epocaAtual();
      if (_chatCartaoPublicado === marca) return;
      const cartao = await _SESSION.carteira.cartaoChat();
      await postJson('/chat/pubkey/register',
        { epoca: cartao.epoca, pubkey: cartao.pubkey, assinatura: cartao.assinatura });
      _chatCartaoPublicado = marca;
    }

    function chatConnectWs(address) {
      if (_chatWs) { try { _chatWs.close(); } catch (_) { } }
      // protocolo da API, não da página: aberta pelo verificador a página é um
      // arquivo local, e um nó em https exige wss
      const apiUrl = new URL(API);
      const proto = apiUrl.protocol === 'https:' ? 'wss' : 'ws';
      const host = apiUrl.host;
      const ws = new WebSocket(`${proto}://${host}/chat/ws/${encodeURIComponent(address)}`);
      _chatWs = ws;

      ws.onmessage = async (e) => {
        try {
          const d = typeof e.data === 'string' && e.data !== 'pong'
            ? JSON.parse(e.data) : null;
          if (!d) return;
          if (d.type === 'desafio') {
            // o nó só avisa de mensagens novas depois que o dono do endereço assina
            if (!_SESSION.carteira || _SESSION.carteira.endereco !== address) { ws.close(); return; }
            ws.send(JSON.stringify(await _SESSION.carteira.assinarDesafioChat(d.desafio)));
          } else if (d.type === 'connected') {
            // ping keepalive a cada 30s, só depois de autenticado
            ws._ping = setInterval(() => {
              if (ws.readyState === 1) ws.send('ping');
            }, 30000);
            _chatUnread = d.pending || 0;
            chatUpdateBadge();
          } else if (d.type === 'new_message') {
            _chatUnread++;
            chatUpdateBadge();
            const fp = d.from_fingerprint || d.from_address?.slice(4, 12) || '?';
            showToast(`💬 Nova mensagem de …${fp}`, 'warn');
          }
        } catch (_) { }
      };

      ws.onclose = (ev) => {
        clearInterval(ws._ping);
        // 4401: o nó recusou a assinatura. Tentar de novo a cada 5s não resolve.
        if (ev && ev.code === 4401) return;
        // só a conexão atual reconecta (uma antiga fechando não abre outra)
        if (_chatWs === ws && _chatAddress) setTimeout(() => chatConnectWs(_chatAddress), 5000);
      };

      ws.onerror = () => { try { ws.close(); } catch (_) { } };
    }

    function chatUpdateBadge() {
      const badge = document.getElementById('chatBadge');
      if (!badge) return;
      if (_chatUnread > 0) {
        badge.textContent = _chatUnread > 99 ? '99+' : String(_chatUnread);
        badge.style.display = 'inline-block';
      } else {
        badge.style.display = 'none';
      }
    }

    async function chatRefreshCount() {
      if (!_chatAddress) {
        document.getElementById('chatOfflineNotice').style.display = 'block';
        return;
      }
      document.getElementById('chatOfflineNotice').style.display = 'none';
      try {
        const r = await apiFetch(`${API}/chat/count/${encodeURIComponent(_chatAddress)}`, { headers: authHeaders() });
        if (!r.ok) return;
        const d = await r.json();
        const el = document.getElementById('chatInboxCount');
        if (el) el.textContent = `${d.count} mensagem${d.count !== 1 ? 's' : ''}`;
      } catch (_) { }
    }

    async function chatSend() {
      const statusEl = document.getElementById('chatSendStatus');
      statusEl.style.display = 'none';

      if (!_chatAddress) {
        showToast('Ative sua carteira primeiro.', 'warn');
        return;
      }
      const toAddr = (document.getElementById('chatToAddress').value || '').trim();
      const msg = (document.getElementById('chatMessage').value || '').trim();
      if (!toAddr) { showToast('Informe o endereço do destinatário.', 'warn'); return; }
      if (!msg) { showToast('Escreva uma mensagem.', 'warn'); return; }

      try { await chatPublicarCartao(); } catch (_) { /* sem isso ainda dá para enviar */ }
      try {
        // busca a chave de trancar do destinatário, confere a prova do dono e
        // cifra AQUI: o nó recebe a mensagem já fechada e assinada
        const rc = await apiFetch(API + '/chat/pubkey/' + encodeURIComponent(toAddr));
        if (!rc.ok) throw new Error((await rc.json().catch(() => ({}))).detail || 'Destinatário não encontrado.');
        const pacote = await _SESSION.carteira.cifrarPara(await rc.json(), msg);
        const r = await postJson('/chat/send', {
          to_address: toAddr, timestamp: pacote.timestamp, encrypted: pacote.encrypted,
        });
        const j = await r.json();
        if (j.ok) {
          document.getElementById('chatMessage').value = '';
          statusEl.textContent = '✓ Mensagem enviada e cifrada!';
          statusEl.style.display = 'inline';
          setTimeout(() => { statusEl.style.display = 'none'; }, 2500);
          showToast('Mensagem enviada com segurança 🔒');
        }
      } catch (e) {
        showToast(friendlyError(e), 'warn');
      }
    }

    async function chatLoadInbox() {
      if (!_chatAddress) {
        showToast('Ative sua carteira primeiro.', 'warn');
        return;
      }
      try { await chatPublicarCartao(); } catch (_) { /* sem isso ainda dá para ler */ }
      try {
        const r = await postJson('/chat/inbox', {});
        const j = await r.json();

        // chegam cifradas: abre com a matriz que só este navegador refaz, e confere
        // o remetente aqui (o "verificado" do nó não conta)
        const abertas = [];
        for (const m of (j.messages || [])) {
          if (!m.encrypted) continue;
          try {
            const aberta = await _SESSION.carteira.decifrar(m);
            m.text = aberta.texto;
            m.verificado = aberta.verificado;
            abertas.push(m.id);
          } catch (_) {
            m.text = '(não foi possível abrir esta mensagem)';
            m.verificado = false;
          }
        }

        // só agora os nós apagam: a confirmação vai assinada, e só com as
        // mensagens que este navegador conseguiu abrir
        if (abertas.length) {
          try {
            const conf = await _SESSION.carteira.assinarConfirmacaoChat(abertas);
            await postJson('/chat/confirmar', conf);
          } catch (_) { /* sem confirmar, elas aparecem de novo na próxima leitura */ }
        }

        _chatUnread = 0;
        chatUpdateBadge();

        const container = document.getElementById('chatMessages');
        const countEl = document.getElementById('chatInboxCount');
        if (countEl) countEl.textContent = '0 mensagens';

        if (!j.messages || j.messages.length === 0) {
          container.innerHTML = '<div class="muted" style="text-align:center;padding:20px 0;">Nenhuma mensagem nova.</div>';
          return;
        }

        container.innerHTML = j.messages.map(m => {
          const ts = m.timestamp ? new Date(m.timestamp).toLocaleString('pt-BR') : '';
          const fp = m.from_fingerprint || m.from_address?.slice(4, 12) || '?';
          return `
            <div style="background:rgba(124,58,237,0.08);border:1px solid rgba(124,58,237,0.22);
                        border-radius:12px;padding:14px 16px;">
              <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
                <div>
                  <span style="font-size:11px;color:#a78bfa;font-weight:700;">De:</span>
                  <span style="font-size:12px;color:#c4b5fd;margin-left:6px;font-family:monospace;">
                    ${escapeHtml(m.from_address)}
                  </span>
                </div>
                <span style="font-size:11px;color:#6b7280;">${escapeHtml(ts)}</span>
              </div>
              <div style="font-size:14px;line-height:1.5;color:#e5e7eb;white-space:pre-wrap;word-break:break-word;">
                ${escapeHtml(m.text)}
              </div>
              <div style="margin-top:8px;font-size:10px;color:${m.verificado ? '#6b7280' : '#f87171'};">
                ${m.verificado
                  ? '✓ Remetente confirmado pela assinatura'
                  : '⚠ Remetente NÃO confirmado: não confie em quem diz ter enviado'}
                · 🔑 Aberta neste navegador · ID: ${escapeHtml(m.id.slice(0, 8))}…
              </div>
            </div>
          `;
        }).join('');

        showToast(`${j.count} mensagem${j.count !== 1 ? 's' : ''} lida${j.count !== 1 ? 's' : ''} e apagada${j.count !== 1 ? 's' : ''}`);
      } catch (e) {
        showToast(friendlyError(e), 'warn');
      }
    }

    // ── Hero: aparece sempre ao carregar, colapsa ao rolar ──
    (function () {
      const hero = document.getElementById('heroSection');
      if (!hero) return;

      let done = false;
      window.addEventListener('scroll', () => {
        if (!done && window.scrollY > 80) {
          done = true;
          hero.classList.add('hero-collapsed');
          setTimeout(() => { hero.style.display = 'none'; }, 560);
        }
      }, { passive: true });
    })();


// ===================== LOJA / MARKETPLACE =====================

const LOJA = { categorias: [], itens: [], ultimaCompra: null }

async function lojaCarregarCategorias() {
  try {
    const j = await (await fetch(API + '/anuncios/categorias')).json()
    LOJA.categorias = j.categorias || []
    const opts = LOJA.categorias.map(c => '<option value="' + c + '">' + c + '</option>').join('')
    const sel = document.getElementById('lojaCategoria')
    if (sel) sel.innerHTML = '<option value="">Todas categorias</option>' + opts
    const selV = document.getElementById('vendCategoria')
    if (selV) selV.innerHTML = opts
  } catch (e) { /* a vitrine ainda funciona sem os filtros */ }
}

function lojaCard(it) {
  const esgotado = !it.disponivel
  const badgeTipo = it.tipo === 'digital'
    ? '<span class="produto-badge digital">digital</span>'
    : '<span class="produto-badge">fisico</span>'
  const badgeEstoque = esgotado
    ? '<span class="produto-badge esgotado">esgotado</span>'
    : '<span class="produto-badge">' + it.estoque + ' em estoque</span>'
  const icone = it.tipo === 'digital' ? '&#128190;' : '&#128230;'
  const regiao = it.regiao ? '<span class="produto-badge">' + escapeHtml(it.regiao) + '</span>' : ''
  return '' +
    '<div class="produto-card">' +
    '  <div class="produto-foto">' + icone + '</div>' +
    '  <div class="produto-body">' +
    '    <div class="produto-titulo">' + escapeHtml(it.titulo) + '</div>' +
    '    <div class="produto-preco">' + it.preco + ' <span style="font-size:11px;">CEDU</span></div>' +
    '    <div class="produto-meta">' + badgeTipo + ' ' + badgeEstoque + ' ' + regiao + '</div>' +
    '    <div class="muted" style="font-size:11px;">' + escapeHtml((it.descricao || '').slice(0, 90)) + '</div>' +
    '    <button class="btn-primary btn-mini" ' + (esgotado ? 'disabled' : '') +
    '      onclick="lojaComprar(\'' + it.listing_id + '\')">' + (esgotado ? 'Esgotado' : 'Comprar') + '</button>' +
    '  </div>' +
    '</div>'
}

async function lojaBuscar() {
  const grid = document.getElementById('lojaGrid')
  const info = document.getElementById('lojaInfo')
  if (!grid) return
  const q = (document.getElementById('lojaBusca') || {}).value || ''
  const cat = (document.getElementById('lojaCategoria') || {}).value || ''
  const ord = (document.getElementById('lojaOrdenar') || {}).value || 'recentes'
  grid.innerHTML = '<div class="muted">carregando...</div>'
  try {
    const url = API + '/anuncios/buscar?q=' + encodeURIComponent(q.trim()) +
      '&categoria=' + cat + '&ordenar=' + ord + '&limite=24'
    const j = await (await fetch(url)).json()
    LOJA.itens = j.itens || []
    if (info) {
      info.textContent = j.total
        ? j.total + ' produto(s)' + (q.trim() ? ' para "' + q.trim() + '"' : '')
        : (q.trim() ? 'Nada encontrado para "' + q.trim() + '".' : 'Nenhum produto anunciado ainda.')
    }
    grid.innerHTML = LOJA.itens.length
      ? LOJA.itens.map(lojaCard).join('')
      : '<div class="muted" style="grid-column:1/-1;">Seja o primeiro a anunciar: aba <b>Vender</b>.</div>'
  } catch (e) {
    grid.innerHTML = ''
    if (info) info.textContent = 'Falha ao carregar a vitrine.'
  }
}

async function lojaComprar(listingId) {
  const it = LOJA.itens.find(x => x.listing_id === listingId)
  if (!it) return
  const aviso = 'Comprar "' + it.titulo + '" por ' + it.preco + ' CEDUCOIN?\n\n' +
    'O valor fica TRAVADO em escrow. O vendedor so recebe quando voce confirmar ' +
    'o recebimento com a chave de entrega.'
  if (!confirm(aviso)) return
  try {
    const r = await postJson('/escrow/criar', getBody({
      vendedor: it.vendedor, valor: it.preco, listing_id: it.listing_id
    }), { para: it.vendedor, valor: CapsulaChaves.paraMicro(it.preco), token: 'CEDUCOIN' })
    const j = await r.json()
    LOJA.ultimaCompra = j
    try { sessionStorage.setItem('capsula_chave_' + j.order_id, j.chave_entrega) } catch (e) { }
    alert('Compra criada!\n\n' +
      'CHAVE DE ENTREGA: ' + j.chave_entrega + '\n\n' +
      'ANOTE ESTA CHAVE. Ela nao e mostrada de novo.\n' +
      'Passe-a ao vendedor SOMENTE quando receber o produto - e ela que libera o pagamento.\n\n' +
      'Ordem: ' + j.order_id)
    const oi = document.getElementById('compraOrderId'); if (oi) oi.value = j.order_id
    const ck = document.getElementById('compraChave'); if (ck) ck.value = j.chave_entrega
    showTab('compras')
    compraConsultar()
  } catch (e) { setErr(friendlyError(e)) }
}

// ---------- vender ----------

async function vendPublicar() {
  const out = document.getElementById('vendOut')
  try {
    setErr('')
    const body = {
      titulo: document.getElementById('vendTitulo').value.trim(),
      preco: parseInt(document.getElementById('vendPreco').value || '0', 10),
      estoque: parseInt(document.getElementById('vendEstoque').value || '1', 10),
      categoria: document.getElementById('vendCategoria').value,
      tipo: document.getElementById('vendTipo').value,
      descricao: document.getElementById('vendDescricao').value.trim(),
      regiao: document.getElementById('vendRegiao').value.trim()
    }
    if (!body.titulo) throw new Error('Informe o titulo.')
    if (!body.preco || body.preco <= 0) throw new Error('Informe um preco valido.')

    const j = await (await postJson('/anuncios/criar', getBody(body))).json()
    out.innerHTML = '<span style="color:var(--green)">Anuncio publicado.</span> ' +
      '<code>' + j.listing_id.slice(0, 12) + '...</code> - aparece na vitrine apos a confirmacao do bloco.'
    showToast('Anuncio publicado.')
    document.getElementById('vendTitulo').value = ''
    document.getElementById('vendPreco').value = ''
    document.getElementById('vendDescricao').value = ''
    vendMeusAnuncios()
  } catch (e) {
    out.textContent = ''
    setErr(friendlyError(e))
  }
}

async function vendMeusAnuncios() {
  const el = document.getElementById('vendLista')
  if (!el) return
  const addrEl = document.getElementById('addr')
  const addr = addrEl ? (addrEl.textContent || '').trim() : ''
  if (!addr || addr === '-' || addr === '—') {
    el.innerHTML = '<div class="muted">Entre com sua conta para ver seus anuncios.</div>'
    return
  }
  el.innerHTML = '<div class="muted">carregando...</div>'
  try {
    const j = await (await fetch(API + '/anuncios/buscar?vendedor=' + encodeURIComponent(addr) + '&limite=50')).json()
    if (!j.itens || !j.itens.length) {
      el.innerHTML = '<div class="muted">Voce ainda nao tem anuncios.</div>'
      return
    }
    el.innerHTML = j.itens.map(function (it) {
      return '<div class="anuncio-linha">' +
        '<div><b>' + escapeHtml(it.titulo) + '</b>' +
        '<div class="muted" style="font-size:11px;">' + it.preco + ' CEDU &middot; estoque ' + it.estoque +
        ' &middot; ' + it.vendas + ' vendida(s) &middot; ' + it.estado + '</div></div>' +
        '<div style="display:flex;gap:6px;">' +
        '<button class="btn-ghost btn-mini" onclick="vendAcao(\'pausar\',\'' + it.listing_id + '\')">Pausar</button>' +
        '<button class="btn-ghost btn-mini" onclick="vendAcao(\'reativar\',\'' + it.listing_id + '\')">Reativar</button>' +
        '<button class="btn-ghost btn-mini" onclick="vendAcao(\'encerrar\',\'' + it.listing_id + '\')">Encerrar</button>' +
        '</div></div>'
    }).join('')
  } catch (e) { el.innerHTML = '<div class="muted">Falha ao carregar.</div>' }
}

async function vendAcao(acao, listingId) {
  try {
    await postJson('/anuncios/' + acao, getBody({ listing_id: listingId }))
    showToast('Anuncio atualizado.')
    vendMeusAnuncios()
  } catch (e) { setErr(friendlyError(e)) }
}

// ---------- compras / escrow ----------

function escrowLinhaTempo(st) {
  const passos = [
    'Pagamento travado no escrow',
    'Vendedor enviou' + (st.rastreio ? ' (rastreio ' + escapeHtml(st.rastreio) + ')' : ''),
    'Voce confirmou com a chave'
  ]
  const idx = st.estado === 'aguardando_envio' ? 0
    : (st.estado === 'em_transito' ? 1 : (st.estado === 'concluida' ? 3 : 1))
  return passos.map(function (txt, i) {
    const cls = i < idx ? 'feito' : (i === idx ? 'atual' : '')
    const bola = i < idx ? '&#10003;' : (i + 1)
    return '<div class="escrow-passo ' + cls + '"><div class="escrow-bola">' + bola + '</div>' + txt + '</div>'
  }).join('')
}

async function compraConsultar() {
  const el = document.getElementById('compraDetalhe')
  if (!el) return
  const oid = ((document.getElementById('compraOrderId') || {}).value || '').trim()
  if (!oid) { el.innerHTML = '<div class="muted">Informe o ID da ordem.</div>'; return }
  el.innerHTML = '<div class="muted">consultando...</div>'
  try {
    const st = await (await fetch(API + '/escrow/' + oid)).json()
    let salva = null
    try { salva = sessionStorage.getItem('capsula_chave_' + oid) } catch (e) { }
    el.innerHTML = '<div style="border:1px solid var(--border);border-radius:10px;padding:12px;">' +
      '<div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;">' +
      '<div><b>' + st.valor + ' ' + st.token + '</b> <span class="muted" style="font-size:11px;">' + st.estado + '</span></div>' +
      '<div class="muted" style="font-size:11px;">vendedor ' + (st.vendedor || '').slice(0, 14) + '...</div></div>' +
      '<div style="margin-top:10px;">' + escrowLinhaTempo(st) + '</div>' +
      (salva ? '<div class="muted" style="font-size:11px;margin-top:8px;">chave guardada nesta sessao: <code>' + salva + '</code></div>' : '') +
      (st.pode_reembolsar_por_prazo ? '<button class="btn-ghost btn-mini" style="margin-top:8px;" onclick="compraReembolsar()">Pedir reembolso (prazo de envio venceu)</button>' : '') +
      '</div>'
    const ck = document.getElementById('compraChave')
    if (salva && ck && !ck.value) ck.value = salva
  } catch (e) { el.innerHTML = '<div class="muted">Ordem nao encontrada.</div>' }
}

async function compraLiberar() {
  const out = document.getElementById('compraOut')
  try {
    setErr('')
    const order_id = (document.getElementById('compraOrderId').value || '').trim()
    const chave = (document.getElementById('compraChave').value || '').trim()
    if (!order_id) throw new Error('Informe o ID da ordem.')
    if (!chave) throw new Error('Informe a chave de entrega.')
    if (!confirm('Confirmar que voce RECEBEU o produto?\n\nO pagamento sera liberado ao vendedor e nao ha como desfazer.')) return

    const j = await (await postJson('/escrow/liberar', getBody({ order_id: order_id, chave: chave }))).json()
    out.innerHTML = '<span style="color:var(--green)">Pagamento liberado ao vendedor (' + j.valor + ' CEDU).</span>'
    showToast('Compra concluida.')
    compraConsultar()
  } catch (e) {
    out.textContent = ''
    setErr(friendlyError(e))
  }
}

async function compraReembolsar() {
  try {
    const order_id = (document.getElementById('compraOrderId').value || '').trim()
    const j = await (await postJson('/escrow/reembolsar', getBody({ order_id: order_id }))).json()
    showToast('Reembolsado: ' + j.valor + ' CEDU de volta.')
    compraConsultar()
  } catch (e) { setErr(friendlyError(e)) }
}

// carrega as categorias assim que a pagina sobe
lojaCarregarCategorias()

// ===================== FEED SOCIAL =====================

function meuEndereco() {
  const el = document.getElementById('addr')
  const v = el ? (el.textContent || '').trim() : ''
  return (v && v !== '-' && v !== '—') ? v : ''
}

function tempoRelativo(ts) {
  const s = Math.max(0, Math.floor(Date.now() / 1000 - (ts || 0)))
  if (s < 60) return 'agora'
  if (s < 3600) return Math.floor(s / 60) + ' min'
  if (s < 86400) return Math.floor(s / 3600) + ' h'
  return Math.floor(s / 86400) + ' d'
}

function feedTextoComHashtags(texto) {
  return escapeHtml(texto).replace(/#(\w{2,30})/g, function (_m, tag) {
    return '<a href="#" onclick="feedFiltrarTag(\'' + tag + '\');return false;" ' +
      'style="color:var(--accent);text-decoration:none;">#' + tag + '</a>'
  })
}

function feedFiltrarTag(tag) {
  const el = document.getElementById('feedHashtag')
  if (el) el.value = '#' + tag
  feedCarregar()
}

function feedCard(p, eu) {
  const meu = eu && p.autor === eu
  const comentarios = (p.comentarios || []).slice(-3).map(function (c) {
    return '<div style="font-size:12px;padding:4px 0;border-top:1px solid var(--border);">' +
      '<span class="muted">' + escapeHtml((c.autor || '').slice(0, 12)) + '...</span> ' +
      escapeHtml(c.texto) + '</div>'
  }).join('')

  return '<div style="border:1px solid var(--border);border-radius:12px;padding:12px;margin-bottom:10px;">' +
    '<div style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;">' +
    '<div class="muted" style="font-size:11px;font-family:\'JetBrains Mono\',monospace;">' +
    escapeHtml((p.autor || '').slice(0, 16)) + '...</div>' +
    '<div class="muted" style="font-size:11px;">' + tempoRelativo(p.criado_em) + '</div></div>' +
    '<div style="margin:8px 0;line-height:1.5;">' + feedTextoComHashtags(p.texto || '') + '</div>' +
    '<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">' +
    '<button class="btn-ghost btn-mini" onclick="feedCurtir(\'' + p.post_id + '\')">' +
    (p.eu_curti ? '♥' : '♡') + ' ' + p.curtidas + '</button>' +
    '<button class="btn-ghost btn-mini" onclick="feedAbrirComentario(\'' + p.post_id + '\')">' +
    '\u{1F4AC} ' + p.comentarios_count + '</button>' +
    (meu ? '<button class="btn-ghost btn-mini" onclick="feedApagar(\'' + p.post_id + '\')">Apagar</button>' : '') +
    '</div>' +
    (comentarios ? '<div style="margin-top:8px;">' + comentarios + '</div>' : '') +
    '<div id="cmt-' + p.post_id + '" style="display:none;margin-top:8px;gap:6px;">' +
    '<input id="cmtInput-' + p.post_id + '" placeholder="Escreva um comentario..." style="width:100%;">' +
    '<button class="btn-primary btn-mini" style="margin-top:6px;" ' +
    'onclick="feedComentar(\'' + p.post_id + '\')">Comentar</button></div>' +
    '</div>'
}

async function feedCarregar() {
  const el = document.getElementById('feedLista')
  if (!el) return
  const eu = meuEndereco()
  const tag = ((document.getElementById('feedHashtag') || {}).value || '').trim().replace(/^#/, '')
  const ord = (document.getElementById('feedOrdenar') || {}).value || 'recentes'
  el.innerHTML = '<div class="muted">carregando...</div>'
  try {
    const url = API + '/posts?limite=30&ordenar=' + ord +
      (tag ? '&hashtag=' + encodeURIComponent(tag) : '') +
      (eu ? '&eu=' + encodeURIComponent(eu) : '')
    const j = await (await fetch(url)).json()
    el.innerHTML = (j.posts && j.posts.length)
      ? j.posts.map(function (p) { return feedCard(p, eu) }).join('')
      : '<div class="muted">' + (tag ? 'Nenhum post com #' + tag + '.' : 'Ainda nao ha publicacoes. Seja o primeiro!') + '</div>'
  } catch (e) {
    el.innerHTML = '<div class="muted">Falha ao carregar o feed.</div>'
  }
}

async function feedPublicar() {
  const out = document.getElementById('postOut')
  try {
    setErr('')
    const texto = (document.getElementById('postTexto').value || '').trim()
    if (!texto) throw new Error('Escreva algo antes de publicar.')
    const j = await (await postJson('/posts/publicar', getBody({ texto: texto }))).json()
    document.getElementById('postTexto').value = ''
    feedAtualizarContador()
    out.innerHTML = '<span style="color:var(--green)">Publicado.</span>' +
      (j.hashtags && j.hashtags.length ? ' hashtags: ' + j.hashtags.map(function (h) { return '#' + h }).join(' ') : '')
    showToast('Post publicado.')
    feedCarregar()
  } catch (e) {
    out.textContent = ''
    setErr(friendlyError(e))
  }
}

async function feedCurtir(postId) {
  try {
    await postJson('/posts/curtir', getBody({ post_id: postId }))
    feedCarregar()
  } catch (e) { setErr(friendlyError(e)) }
}

function feedAbrirComentario(postId) {
  const box = document.getElementById('cmt-' + postId)
  if (!box) return
  box.style.display = box.style.display === 'none' ? 'block' : 'none'
  if (box.style.display === 'block') {
    const inp = document.getElementById('cmtInput-' + postId)
    if (inp) inp.focus()
  }
}

async function feedComentar(postId) {
  try {
    const inp = document.getElementById('cmtInput-' + postId)
    const texto = (inp.value || '').trim()
    if (!texto) throw new Error('Escreva o comentario.')
    await postJson('/posts/comentar', getBody({ post_id: postId, texto: texto }))
    inp.value = ''
    showToast('Comentario enviado.')
    feedCarregar()
  } catch (e) { setErr(friendlyError(e)) }
}

async function feedApagar(postId) {
  if (!confirm('Apagar este post?')) return
  try {
    await postJson('/posts/apagar', getBody({ post_id: postId }))
    showToast('Post apagado.')
    feedCarregar()
  } catch (e) { setErr(friendlyError(e)) }
}

function feedAtualizarContador() {
  const t = document.getElementById('postTexto')
  const c = document.getElementById('postContador')
  if (t && c) c.textContent = (t.value || '').length + '/1000'
}

document.addEventListener('input', function (ev) {
  if (ev.target && ev.target.id === 'postTexto') feedAtualizarContador()
})


// ===================== ASSINAR DOCUMENTO POR LINK =====================
// Substitui a sign.html. Roda dentro da interface — a mesma que o verificador
// confere — e quem assina usa a própria carteira, com a seed no navegador.

let _ASSINATURA = null;   // { token, doc, conferido, pendente }
const _ROTULO_PAPEL = { cliente: 'Cliente', advogado: 'Advogado / Representante', signer: 'Signatário' };
let _OPCOES_PAPEL = null;

function tokenDeAssinaturaNaEntrada() {
  const v = window.CAPSULA_VERIFICADO;
  if (v && v.assinar) return String(v.assinar);
  const m = /[#&]assinar=([A-Za-z0-9_-]{20,128})/.exec(location.hash || '');
  return m ? m[1] : '';
}

function abertoSemVerificador() {
  const h = location.hostname;
  return !window.CAPSULA_VERIFICADO && !(h === 'localhost' || h === '127.0.0.1' || h === '[::1]');
}

function _elA(id) { return document.getElementById(id); }

function fecharAssinatura() {
  _elA('assinaturaModal').style.display = 'none';
  document.body.style.overflow = '';
}

async function abrirAssinatura(token) {
  _ASSINATURA = { token, doc: null, conferido: null, pendente: false };
  _elA('assinaturaModal').style.display = 'block';
  document.body.style.overflow = 'hidden';
  _elA('assinaturaAviso').hidden = !abertoSemVerificador();
  _elA('assinaturaDoc').hidden = true;
  _elA('assinaturaStatus').textContent = 'Carregando documento…';
  _elA('assinaturaResultado').style.display = 'none';
  try {
    _ASSINATURA.doc = await getJson('/sign/resolve?token=' + encodeURIComponent(token));
    await desenharAssinatura();
  } catch (e) {
    _elA('assinaturaStatus').textContent = 'Este link não abre um documento: ' + friendlyError(e) +
      ' (links de assinatura valem para uma assinatura só).';
  }
}

async function desenharAssinatura() {
  const d = _ASSINATURA.doc;
  const m = d.manifest || {};
  _elA('assinaturaStatus').textContent = '';
  _elA('assinaturaDoc').hidden = false;
  _elA('assinaturaArquivo').textContent = d.filename || '(sem nome)';
  _elA('assinaturaModo').textContent = d.access_mode === 'public' ? 'Público' : 'Privado';
  _elA('assinaturaContrato').textContent = m.contract_status === 'sealed' ? 'Selado' : 'Aguardando';
  _elA('assinaturaDono').textContent = d.fingerprint + ' · documento nº ' + d.bid;
  _elA('assinaturaFileHash').textContent = d.file_hash || '—';
  _elA('assinaturaConferencia').textContent = '';
  _elA('assinaturaPreview').textContent = '';

  // o papel vem do link, gravado no nó por quem convidou: aqui só se mostra
  const sel = _elA('assinaturaPapel');
  if (_OPCOES_PAPEL === null) _OPCOES_PAPEL = sel.innerHTML;
  const nota = _elA('assinaturaPapelNota');
  if (d.papel) {
    sel.innerHTML = '';
    const opt = document.createElement('option');
    opt.value = d.papel;
    opt.textContent = _ROTULO_PAPEL[d.papel] || d.papel;
    sel.appendChild(opt);
    sel.disabled = true;
    nota.textContent = 'Este link é para assinar como ' + opt.textContent + '. O papel foi definido por quem enviou o link.';
  } else {
    sel.innerHTML = _OPCOES_PAPEL;
    sel.disabled = false;
    nota.textContent = 'Link antigo, sem papel definido: escolha o seu.';
  }

  const conteudo = _elA('assinaturaConteudo');
  if (d.preview_url) {
    conteudo.innerHTML = 'Documento público. Baixe e confira: o navegador calcula o hash e compara com o que vai ser assinado.<br>' +
      '<button class="btn-mini btn-ghost" style="margin-top:6px;" onclick="assinaturaConferirPublico()">Baixar e conferir</button>';
  } else {
    conteudo.innerHTML = 'Documento privado: só o dono consegue abrir. Se você recebeu o arquivo por outro meio, ' +
      'confira aqui — ele não sai deste computador.<br>' +
      '<input type="file" style="margin-top:6px;" onchange="assinaturaConferirLocal(this)">';
  }

  // assinaturas: conferidas AQUI; o "conferencia" que o nó manda não conta
  const lista = _elA('assinaturaLista');
  const sigs = m.signatures || [];
  if (!sigs.length) { lista.textContent = 'Nenhuma ainda.'; return; }
  const doc = { merkle_root: d.merkle_root, file_hash: d.file_hash, dono_fingerprint: d.fingerprint, bid: d.bid };
  const linhas = await Promise.all(sigs.map(async s => {
    const ok = await CapsulaChaves.assinaturaDocumentoValida(s, doc);
    return '<div style="padding:4px 0;color:' + (ok ? 'var(--green)' : '#f87171') + ';">' +
      (ok ? '✓ ' : '⚠ ') + escapeHtml(s.role || '?') + ' · <code style="display:inline;">' +
      escapeHtml(s.address || '?') + '</code>' +
      (ok ? '' : ' — não confere: não conta para o contrato') + '</div>';
  }));
  lista.innerHTML = linhas.join('');
}

function _marcarConferencia(ok, origem) {
  _ASSINATURA.conferido = ok;
  const el = _elA('assinaturaConferencia');
  el.style.color = ok ? 'var(--green)' : '#f87171';
  el.textContent = ok
    ? '✓ O ' + origem + ' é exatamente o documento que você vai assinar (hash confere).'
    : '✕ O ' + origem + ' NÃO é o documento deste link (hash diferente). Não assine.';
}

async function assinaturaConferirPublico() {
  const d = _ASSINATURA.doc;
  try {
    const r = await apiFetch(API + d.preview_url);
    if (!r.ok) throw new Error('o nó não entregou o arquivo');
    const tipo = r.headers.get('content-type') || '';
    const bytes = new Uint8Array(await r.arrayBuffer());
    const ok = (await CapsulaChaves.sha256Hex(bytes)) === d.file_hash;
    _marcarConferencia(ok, 'arquivo entregue pelo nó');
    if (ok) _mostrarPreview(bytes, tipo, d.filename || 'documento');
  } catch (e) {
    _elA('assinaturaConferencia').textContent = 'Não foi possível baixar: ' + friendlyError(e);
  }
}

async function assinaturaConferirLocal(input) {
  const f = input.files && input.files[0];
  if (!f) return;
  const bytes = new Uint8Array(await f.arrayBuffer());
  const ok = (await CapsulaChaves.sha256Hex(bytes)) === _ASSINATURA.doc.file_hash;
  _marcarConferencia(ok, 'arquivo que você escolheu');
  if (ok) _mostrarPreview(bytes, f.type, f.name);
}

// Só formatos que não executam código: imagem, PDF e texto puro.
function _mostrarPreview(bytes, tipo, nome) {
  const box = _elA('assinaturaPreview');
  box.textContent = '';
  const blob = new Blob([bytes], { type: tipo || 'application/octet-stream' });
  const url = URL.createObjectURL(blob);
  if (/^image\/(png|jpeg|gif|webp|svg\+xml)/.test(tipo)) {
    const img = document.createElement('img'); img.src = url; img.alt = nome;
    img.style.maxWidth = '100%'; img.style.borderRadius = '8px'; box.appendChild(img);
  } else if (tipo.startsWith('application/pdf')) {
    const fr = document.createElement('iframe'); fr.src = url; fr.setAttribute('sandbox', '');
    fr.style.cssText = 'width:100%;height:50vh;border:0;border-radius:8px;'; box.appendChild(fr);
  } else if (tipo.startsWith('text/plain') || tipo.startsWith('application/json')) {
    const pre = document.createElement('pre'); pre.style.cssText = 'white-space:pre-wrap;max-height:40vh;overflow:auto;margin:0;';
    pre.textContent = new TextDecoder().decode(bytes); box.appendChild(pre);
  } else {
    box.textContent = 'Sem pré-visualização para ' + (tipo || 'este tipo') + '. O hash confere.';
  }
}

async function assinaturaAssinar() {
  const res = _elA('assinaturaResultado');
  const d = _ASSINATURA && _ASSINATURA.doc;
  if (!d) return;
  if (!carteiraAberta()) {
    _ASSINATURA.pendente = true;
    fecharAssinatura();
    showToast('Entre com a sua carteira: o documento abre de novo em seguida.', 'warn');
    const campo = document.getElementById('mnemonic');
    if (campo) { campo.scrollIntoView({ block: 'center' }); campo.focus(); }
    return;
  }
  if (_ASSINATURA.conferido === false) {
    showRes(res, false, 'O arquivo conferido não é este documento. Assinatura cancelada.');
    return;
  }
  if (_ASSINATURA.conferido === null && !confirm(
    'Você ainda não conferiu o conteúdo deste documento.\n\n' +
    'A assinatura vale para o arquivo com hash ' + d.file_hash.slice(0, 16) + '…\n' +
    'Assinar mesmo assim?')) return;

  const papel = d.papel || _elA('assinaturaPapel').value;
  try {
    const assinatura = await _SESSION.carteira.assinarDocumento({
      merkle_root: d.merkle_root, file_hash: d.file_hash, papel,
      dono_fingerprint: d.fingerprint, bid: d.bid,
    });
    const r = await postJson('/sign/by-token?token=' + encodeURIComponent(_ASSINATURA.token),
      { role: papel, assinatura });
    const j = await r.json();
    showRes(res, true, '✓ Assinado como ' + papel + '. Contrato: ' +
      (j.contract_status === 'sealed' ? 'selado (todas as partes assinaram).' : 'aguardando as outras partes.'));
    try { history.replaceState(null, '', location.pathname + location.search); } catch (_) { }
  } catch (e) {
    showRes(res, false, friendlyError(e));
  }
}

// depois do login, volta para o documento que estava sendo assinado
const _activateAntesDaAssinatura = activate;
activate = async function () {
  const j = await _activateAntesDaAssinatura.apply(this, arguments);
  if (_ASSINATURA && _ASSINATURA.pendente) {
    _ASSINATURA.pendente = false;
    _elA('assinaturaModal').style.display = 'block';
    document.body.style.overflow = 'hidden';
  }
  return j;
};

(function () {
  const t = tokenDeAssinaturaNaEntrada();
  if (t) abrirAssinatura(t);
})();
