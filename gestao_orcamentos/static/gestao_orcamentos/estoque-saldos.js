const resumo = document.getElementById("saldos-conteudo");
const controles = document.getElementById("saldos-controles");
const busca = document.getElementById("procurar-saldo");
const semResultado = document.getElementById("saldos-sem-resultado");
const atualizar = document.getElementById("atualizar-saldos");
const horario = document.getElementById("horario-saldos");
const filtros = Array.from(controles.querySelectorAll("button[data-situacao]"));
const formatoHora = new Intl.DateTimeFormat("pt-BR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
let filtro = "todos";
let ultimaResposta = resumo.innerHTML.trim();
let emAndamento = false;

function normalizar(texto) {
    return texto.toLocaleLowerCase("pt-BR").normalize("NFD").replace(/\p{Diacritic}/gu, "");
}

function filtrarSaldos() {
    const termos = normalizar(busca.value).trim().split(/\s+/);
    const linhas = Array.from(resumo.querySelectorAll("[data-material]"));
    for (const linha of linhas) {
        const texto = normalizar(linha.dataset.termos);
        linha.hidden = !(filtro === "todos" || filtro === linha.dataset.situacao)
            || !termos.every((termo) => texto.includes(termo));
    }
    for (const grupo of resumo.querySelectorAll("[data-grupo]")) {
        grupo.hidden = !grupo.querySelector("[data-material]:not([hidden])");
    }
    for (const secao of resumo.querySelectorAll("[data-secao]")) {
        secao.hidden = !secao.querySelector("[data-grupo]:not([hidden])");
    }
    semResultado.hidden = !linhas.length || linhas.some((linha) => !linha.hidden);
}

async function atualizarSaldos() {
    if (emAndamento || document.hidden) return;
    emAndamento = true;
    try {
        const resposta = await fetch(resumo.dataset.atualizacao, { cache: "no-store" });
        if (!resposta.ok || resposta.headers.get("X-Gestao-Saldos") !== "1") {
            throw new Error("Consulta indisponível");
        }
        const conteudo = (await resposta.text()).trim();
        if (conteudo !== ultimaResposta) {
            const foco = resumo.contains(document.activeElement) ? document.activeElement.id : "";
            resumo.innerHTML = conteudo;
            ultimaResposta = conteudo;
            filtrarSaldos();
            if (foco) (document.getElementById(foco) || atualizar).focus({ preventScroll: true });
        }
        horario.textContent = "Atualizado às " + formatoHora.format(new Date());
    } catch {
        horario.textContent = "Consulta temporariamente indisponível. Tente Atualizar saldos.";
    } finally {
        emAndamento = false;
    }
}

controles.hidden = false;
horario.hidden = false;
horario.textContent = "Atualizado às " + formatoHora.format(new Date());
busca.addEventListener("input", filtrarSaldos);
for (const botao of filtros) {
    botao.addEventListener("click", () => {
        filtro = botao.dataset.situacao;
        for (const opcao of filtros) opcao.setAttribute("aria-pressed", opcao === botao ? "true" : "false");
        filtrarSaldos();
    });
}
atualizar.addEventListener("click", (evento) => {
    evento.preventDefault();
    atualizarSaldos();
});
window.addEventListener("pageshow", (evento) => {
    if (evento.persisted) atualizarSaldos();
});
document.addEventListener("visibilitychange", atualizarSaldos);
window.setInterval(atualizarSaldos, 10000);
