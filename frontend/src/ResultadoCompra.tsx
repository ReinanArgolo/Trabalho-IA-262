import { useId, useState } from "react";
import { type LinhaCompra, type Plano, reais, resumirPlanos, type Resultado } from "./cesta";
import estilos from "./App.module.css";

const normalizarTermo = (termo: string) => termo.trim().replace(/\s+/g, " ")
	.slice(0, 150).trim().normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

const statusConcluidos = new Set([
	"coletado", "encontrado", "ok", "sem_resultados", "sem_observacoes_validas",
]);

type AcoesResultado = {
	aoRevisar?: () => void;
	aoCompararConfirmados?: () => void;
	aoSubstituir?: () => void;
	aoManter?: () => void;
};

const formatoData = new Intl.DateTimeFormat("pt-BR", { timeZone: "America/Bahia" });

function formatoFonte(linha: LinhaCompra, tipo: Resultado["tipo"]) {
	if (tipo === "simulado") return "Dado fictício · Ver lote";
	const data = linha.data ? new Date(linha.data) : null;
	if (!data || Number.isNaN(data.getTime())) return "Fonte, data e lote";
	const dia = formatoData.format(data);
	if (linha.historico) return `Histórico de ${dia} · Ver lote`;
	return formatoData.format(new Date()) === dia ? "Coletado hoje · Ver lote" : `Coletado em ${dia} · Ver lote`;
}

function SemPlano({ resultado, historico, aoRevisar, aoCompararConfirmados, aoSubstituir, aoManter }: {
	resultado: Resultado;
	historico: boolean;
} & AcoesResultado) {
	const buscas = new Map(resultado.atualizacoes?.map((busca) =>
		[normalizarTermo(busca.termo), busca],
	));
	const falhas: string[] = [];
	const verificacao: string[] = [];
	const timeouts: string[] = [];
	const emColeta: string[] = [];
	const pendentes: string[] = [];
	const semPreco: string[] = [];
	const semUnidade: string[] = [];
	const observacoes = new Set(resultado.observacoesPorItem?.map(({ termo }) => normalizarTermo(termo)));
	for (const item of resultado.faltantes) {
		const termo = normalizarTermo(item.termo);
		const busca = buscas.get(termo);
		if (busca?.motivo === "verificacao_portal") {
			verificacao.push(item.pedido);
		} else if (busca?.motivo === "timeout_portal" || busca?.motivo === "timeout_portal_pausado") {
			timeouts.push(item.pedido);
		} else if (busca?.status === "pendente" || busca?.status === "em_coleta") {
			emColeta.push(item.pedido);
		} else if (!busca || statusConcluidos.has(busca.status)) {
			(observacoes.has(termo) ? semUnidade : semPreco).push(item.pedido);
		} else if (["erro", "falhou", "atualizacao_indisponivel"].includes(busca.status)) {
			falhas.push(item.pedido);
		} else {
			pendentes.push(item.pedido);
		}
	}
	const lista = new Intl.ListFormat("pt-BR");
	const confirmados = resultado.confirmados ?? [];
	const melhorParcial = resultado.parcial?.ranking[0];
	const similares = resultado.parcial?.substituicoes ?? [];
	const cotacoes = [...new Map(resultado.observacoesPorItem?.flatMap(({ ofertas }) =>
		ofertas.filter(({ formato_venda }) => formato_venda !== "possivel_porcao").slice(0, 2)
			.map((oferta) => [`${oferta.lote_id}-${oferta.registro_csv}`, oferta] as const),
	)).values()];
	const porcaoAmbigua = resultado.observacoesPorItem?.some(({ ofertas }) =>
		ofertas.some(({ formato_venda }) => formato_venda === "possivel_porcao"),
	);
	return (
		<div className={estilos.resultado}>
		{historico && <p className={estilos.aviso}>Comparação anterior. A cesta ou as condições mudaram.</p>}
		<header className={estilos.destaque}>
			<h2>{confirmados.length > 0 ? "Encontrei preços para parte da cesta" : "Cesta sem cotação completa"} em {resultado.cidade}</h2>
			{semPreco.length > 0 && (
				<p>Não encontrei preço compatível para {lista.format(semPreco)}.</p>
			)}
			{semUnidade.length > 0 && (
				<p>Encontrei cotações para {lista.format(semUnidade)}, mas não consegui calcular as quantidades pedidas com segurança.</p>
			)}
			{falhas.length > 0 && (
				<p>Não consegui atualizar o preço de {lista.format(falhas)}. Mantive os dados já consultados.</p>
			)}
			{verificacao.length > 0 && (
				<p>O portal pediu verificação humana para {lista.format(verificacao)}. A busca ficou pausada; isso não significa que o produto esteja em falta. Você pode tentar atualizar mais tarde.</p>
			)}
			{timeouts.length > 0 && (
				<p>O portal não respondeu a tempo para {lista.format(timeouts)}. Isso não confirma ausência do produto.</p>
			)}
			{emColeta.length > 0 && (
				<p role={historico ? undefined : "status"}>
					{historico ? "A busca ainda estava em andamento para" : "Ainda estou buscando preços para"} {lista.format(emColeta)}.
				</p>
			)}
			{pendentes.length > 0 && (
				<p>A busca não terminou para {lista.format(pendentes)}. Você pode atualizar depois ou revisar a cesta.</p>
			)}
			{resultado.faltantes.length === 0 && (
				<p>Encontrei preços para todos os itens, mas as lojas consultadas não cobrem a cesta no limite escolhido.</p>
			)}
			{resultado.outrasMarcas?.map(({ produto, marca_pedida, marcas_disponiveis }) => (
				<p key={`${produto}-${marca_pedida}`}>
					Há preço de {produto} para {lista.format(marcas_disponiveis)}. Mantive {marca_pedida}.
					Se aceitar outra marca, diga isso no chat ou revise a cesta.
				</p>
			))}
			{resultado.historicoStatus === "indisponivel" && (
				<p>Não consegui consultar o histórico agora. Mantive os preços já confirmados.</p>
			)}
			{resultado.historicoStatus === "consultado" && resultado.faltantes.length > 0 && (
				<p>Consultei também o histórico de {resultado.cidade}. Os itens pendentes continuam fora do subtotal.</p>
			)}
			{melhorParcial && (
				<p><strong>Subtotal parcial: {reais(melhorParcial.subtotal_centavos)}</strong> em {melhorParcial.filial} ({melhorParcial.cobertos} {melhorParcial.cobertos === 1 ? "item" : "itens"}). Não é o total da cesta.</p>
			)}
			{similares.map(({ linha }) => (
				<p key={linha.itemId}>
					Similar em {linha.filial}: {linha.marca} · {reais(linha.subtotal)}
					{linha.historico ? ` (${formatoFonte(linha, resultado.tipo).split(" · ")[0]})` : ""}.
				</p>
			))}
			{aoRevisar && (
				<div className={estilos.acoesResultado}>
					<button type="button" className={estilos.secundario} onClick={aoRevisar}>Revisar cesta</button>
					{confirmados.length > 0 && resultado.faltantes.length > 0 && aoCompararConfirmados && (
						<button type="button" className={estilos.secundario} onClick={aoCompararConfirmados}>
							Comparar só os itens encontrados
						</button>
					)}
					{resultado.faltantes.length > 0 && aoSubstituir && (
						<button type="button" className={estilos.secundario} onClick={aoSubstituir}>
							Substituir por similar mais barato
						</button>
					)}
					{resultado.faltantes.length > 0 && aoManter && (
						<button type="button" className={estilos.secundario} onClick={aoManter}>
							Manter na lista sem preço
						</button>
					)}
				</div>
			)}
		</header>
		{confirmados.length > 0 && (
			<details open className={estilos.compras} aria-label="Preços confirmados por item">
				<summary>Ver onde comprar</summary>
				<h3>Preços confirmados por item</h3>
				<ListaPlano linhas={confirmados} resultado={resultado} />
				{(resultado.parcial?.ranking.length ?? 0) > 1 && (
					<details>
						<summary>Ver outros mercados</summary>
						<ol aria-label="Classificação por quantidade de itens e subtotal">
							{resultado.parcial?.ranking.slice(1).map(({ filial, endereco, cobertos, subtotal_centavos }) => (
								<li key={`${filial}-${endereco}`}>
									{filial}: {cobertos} {cobertos === 1 ? "item" : "itens"} · {reais(subtotal_centavos)}
								</li>
							))}
						</ol>
					</details>
				)}
			</details>
		)}
		{!!cotacoes.length && (
			<section className={estilos.compras}>
				<h3>Cotações não incluídas no cálculo</h3>
				<ul className={estilos.lacunas}>
					{cotacoes.map((oferta) => (
						<li key={`${oferta.lote_id}-${oferta.registro_csv}`}>
							<strong>{oferta.descricao} · {reais(oferta.preco_centavos)}</strong>
							<p>{oferta.filial} — {oferta.endereco}</p>
							<p>{oferta.formato_venda === "kg_nao_confirmado"
								? "A descrição menciona kg, mas o portal não confirma que este é o preço por kg."
								: "Sem confirmação suficiente para converter este valor na quantidade pedida."}</p>
							<details className={estilos.proveniencia}>
								<summary>{oferta.source_type === "historical" ? "Cotação histórica · Ver lote" : "Fonte, data e lote"}</summary>
								<p>{oferta.fonte} · {oferta.observado_em} · {oferta.lote_id}, registro {oferta.registro_csv}.</p>
							</details>
						</li>
					))}
				</ul>
			</section>
		)}
		{porcaoAmbigua && <p className={estilos.rodapeResultado}>
			Possíveis porções foram excluídas: não há confirmação de venda como embalagem de mercado.
		</p>}
		</div>
	);
}

function descricao(plano: Plano) {
	return plano.lojas === 1 ? "Tudo em uma loja" : "Compra em duas lojas";
}

function Destaque({ resultado }: { resultado: Resultado }) {
	const { uma, duas, menor, empate, pendente } = resumirPlanos(
		resultado.planos,
	);
	const total = menor?.total;
	const conhecido = total !== null && total !== undefined;
	const diferenca =
		uma && duas && duas.total !== null && uma.total !== null
			? Math.abs(duas.total - uma.total)
			: null;

	let titulo = "Onde comprar";
	let valor: string | undefined;
	let explicacao = "";
	if (pendente && duas) {
		titulo = uma ? "Compare uma ou duas lojas" : "Única opção encontrada: duas lojas";
		valor = uma ? undefined : reais(duas.produtos);
		explicacao = uma
			? `Uma loja: ${reais(uma.produtos)}. Duas lojas: ${reais(duas.produtos)} em produtos. Dividir só compensa se o deslocamento custar menos que ${reais(uma.produtos - duas.produtos)}.`
			: "Este é o subtotal dos produtos. Só há plano completo em duas lojas, e falta informar o deslocamento.";
	} else if (conhecido) {
		titulo = empate ? "Os dois planos custam o mesmo" : descricao(menor);
		valor = reais(total);
		explicacao = empate
			? "Se preferir fazer uma só parada, você paga o mesmo valor."
			: diferenca
				? `Você paga ${reais(diferenca)} a menos que na outra opção.`
				: duas?.total === null
					? "Dividir a compra não reduz o custo dos produtos."
					: "Menor custo entre as opções completas disponíveis.";
	}

	return (
		<header className={estilos.destaque}>
			<p className={estilos.sobretitulo}>Comparação em {resultado.cidade}</p>
			<h2>{titulo}</h2>
			{valor && <p className={estilos.valorPrincipal}>{valor}</p>}
			<p className={estilos.descricao}>{explicacao}</p>
			{conhecido &&
				!pendente &&
				resultado.orcamento !== null &&
				total > resultado.orcamento && (
					<p className={estilos.aviso} role="status">
						Esta opção passa {reais(total - resultado.orcamento)} do seu
						orçamento.
					</p>
				)}
		</header>
	);
}

function ListaPlano({
	linhas,
	resultado,
}: {
	linhas: Plano["linhas"];
	resultado: Resultado;
}) {
	const filiais = new Map<string, Plano["linhas"]>();
	for (const linha of linhas) {
		const itens = filiais.get(linha.filialId) ?? [];
		itens.push(linha);
		filiais.set(linha.filialId, itens);
	}

	return Array.from(filiais, ([id, itens]) => (
		<section className={estilos.filial} key={id}>
			<h3>{itens[0].filial}</h3>
			{itens[0].endereco && <p className={estilos.enderecoLoja}>{itens[0].endereco}</p>}
			{resultado.tipo === "simulado" && <p className={estilos.metadado}>Loja fictícia</p>}
			<ul className={estilos.linhasCompra}>
				{itens.map((linha) => (
					<li className={estilos.itemCompraDetalhado} key={linha.itemId}>
						<div>
							<strong>
								{linha.produto.charAt(0).toLocaleUpperCase("pt-BR") + linha.produto.slice(1)}
								{linha.marca && ` · Marca ${linha.marca}`}
							</strong>
							<dl className={estilos.medidasCompra}>
								<div><dt>Pedido</dt><dd>{linha.solicitado}</dd></div>
								<div><dt>O que levar</dt><dd>{linha.formatoVenda === "kg"
									? linha.comprado
									: `${linha.embalagens} × ${linha.embalagem}${linha.comprado ? ` (${linha.comprado} no total)` : ""}`}</dd></div>
								<div><dt>Preço por {linha.formatoVenda}</dt><dd>{reais(linha.preco)}</dd></div>
								<div><dt>Subtotal do item</dt><dd>{reais(linha.subtotal)}</dd></div>
							</dl>
							<details className={estilos.proveniencia}>
								<summary>{formatoFonte(linha, resultado.tipo)}</summary>
								<p>Fonte: {linha.fonte}. Coleta: {linha.data}. Lote: {linha.lote}.
									{linha.registro !== undefined && ` Registro: ${linha.registro}.`}</p>
							</details>
						</div>
					</li>
				))}
			</ul>
		</section>
	));
}

function Ajuste({ resultado }: { resultado: Resultado }) {
	const ajuste = resultado.ajuste;
	if (!ajuste) return null;
	const plano = ajuste.plano;
	if (ajuste.status === "dentro_do_orcamento" && plano) {
		return (
			<p className={estilos.aviso}>
				Dentro do orçamento: {reais(plano.total_centavos)}.
				{plano.trocas.length > 0
					? ` Trocas mínimas: ${plano.trocas.map((troca) => `${troca.produto}: ${troca.de} → ${troca.para}`).join("; ")}.`
					: " Sem trocar marcas."}
			</p>
		);
	}
	if (
		ajuste.status === "depende_do_deslocamento" &&
		ajuste.alternativa_condicional
	) {
		const alternativa = ajuste.alternativa_condicional;
		return (
			<p className={estilos.aviso}>
				Produtos: {reais(alternativa.subtotal_centavos)}. Cabe no orçamento se o deslocamento custar até{" "}
				{reais(alternativa.taxa_maxima_centavos)}.
				{alternativa.trocas.map((troca) =>
					` Trocar ${troca.produto} de ${troca.de} para ${troca.para}.`
				)}
			</p>
		);
	}
	if (ajuste.excesso_minimo_centavos !== undefined) {
		return (
			<p className={estilos.aviso}>
				Nenhuma opção cabe no orçamento. Excesso de pelo menos{" "}
				{reais(ajuste.excesso_minimo_centavos)}.
			</p>
		);
	}
	return (
		<p className={estilos.aviso}>Sem cobertura para verificar o orçamento.</p>
	);
}

export function ResultadoCompra({
	resultado,
	historico,
	...acoes
}: {
	resultado: Resultado;
	historico: boolean;
} & AcoesResultado) {
	const tituloCompra = useId();
	const planos = resultado.planos;
	const ajustado = resultado.ajuste?.status === "dentro_do_orcamento" && resultado.ajuste.plano?.trocas.length
		? resultado.ajuste.plano
		: null;
	const condicional = resultado.ajuste?.status === "depende_do_deslocamento"
		? resultado.ajuste.alternativa_condicional
		: null;
	const recomendado = condicional ?? ajustado;
	const { menor: padrao } = resumirPlanos(planos);
	const [lojas, selecionar] = useState(padrao?.lojas);
	const selecionado = planos.find((plano) => plano.lojas === lojas) ?? padrao;
	if (!planos.length && !recomendado) {
		return <SemPlano resultado={resultado} historico={historico} {...acoes} />;
	}

	return (
		<div className={estilos.resultado}>
			{historico && (
				<p className={estilos.aviso}>
					Comparação anterior. A cesta ou as condições mudaram depois deste
					resultado.
				</p>
			)}
			{recomendado ? (
				<header className={estilos.destaque}>
					<p className={estilos.sobretitulo}>Comparação em {resultado.cidade}</p>
					<h2>{condicional ? "Onde comprar se o deslocamento couber no orçamento" : "Onde comprar com as trocas de marca"}</h2>
				</header>
			) : <Destaque resultado={resultado} />}
			{(planos.some((plano) => plano.linhas.some((linha) => linha.historico))
				|| recomendado?.linhas.some((linha) => linha.historico)) && (
				<p className={estilos.aviso}>
					A comparação usa cotações históricas. Confira a data de cada preço nos detalhes.
				</p>
			)}
			<Ajuste resultado={resultado} />
			<section className={estilos.compras} aria-labelledby={tituloCompra}>
				<div className={estilos.tituloSecao}>
					<h2 id={tituloCompra}>Onde comprar e o que levar</h2>
					{planos.length > 1 && !recomendado && (
						<label className={estilos.seletorPlano}>
							<span className={estilos.somenteLeitor}>Plano para detalhar</span>
							<select value={selecionado?.lojas} onChange={(evento) =>
								selecionar(Number(evento.target.value) as 1 | 2)}>
								{planos.map((plano) => <option key={plano.lojas} value={plano.lojas}>{descricao(plano)}</option>)}
							</select>
						</label>
					)}
				</div>
				<ListaPlano linhas={recomendado?.linhas ?? selecionado?.linhas ?? []} resultado={resultado} />
			</section>
			{planos.length > 0 && (
				<section className={estilos.comparacao} aria-label="Custos das opções completas">
					{planos.map((plano) => (
						<section className={estilos.opcao} key={plano.lojas}>
							<h3>{descricao(plano)}</h3>
							<dl>
								<div><dt>Produtos</dt><dd>{reais(plano.produtos)}</dd></div>
								{plano.lojas === 2 && <div><dt>Deslocamento extra</dt>
									<dd>{plano.deslocamento === null ? "Não informado" : reais(plano.deslocamento)}</dd>
								</div>}
								<div className={estilos.total}><dt>Total</dt>
									<dd>{plano.total === null ? "Falta o deslocamento" : reais(plano.total)}</dd>
								</div>
							</dl>
						</section>
					))}
				</section>
			)}
			<p className={estilos.rodapeResultado}>
				{resultado.tipo === "simulado"
					? "Preços fictícios para demonstração. Não representam ofertas nem estoque."
					: resultado.lote
						? "Preços observados não confirmam estoque. Confira data, fonte e lote nos detalhes de cada item."
						: "Nenhum lote real elegível foi encontrado para esta cidade."}
			</p>
		</div>
	);
}
