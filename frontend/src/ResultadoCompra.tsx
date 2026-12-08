import { useId, useState } from "react";
import { type Plano, reais, resumirPlanos, type Resultado } from "./cesta";
import estilos from "./App.module.css";

const normalizarTermo = (termo: string) => termo.trim().replace(/\s+/g, " ")
	.slice(0, 150).trim().normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

const statusConcluidos = new Set([
	"coletado", "encontrado", "ok", "sem_resultados", "sem_observacoes_validas",
]);

function SemPlano({ resultado, historico }: { resultado: Resultado; historico: boolean }) {
	const buscas = new Map(resultado.atualizacoes?.map((busca) =>
		[normalizarTermo(busca.termo), busca],
	));
	const falhas: string[] = [];
	const verificacao: string[] = [];
	const pendentes: string[] = [];
	const semPreco: string[] = [];
	const semUnidade: string[] = [];
	const observacoes = new Set(resultado.observacoesPorItem?.map(({ termo }) => normalizarTermo(termo)));
	for (const item of resultado.faltantes) {
		const termo = normalizarTermo(item.termo);
		const busca = buscas.get(termo);
		if (busca?.motivo === "verificacao_portal") {
			verificacao.push(item.pedido);
		} else if (!busca || statusConcluidos.has(busca.status)) {
			(observacoes.has(termo) ? semUnidade : semPreco).push(item.pedido);
		} else if (busca.status === "erro" || busca.status === "falhou") {
			falhas.push(item.pedido);
		} else {
			pendentes.push(item.pedido);
		}
	}
	const lista = new Intl.ListFormat("pt-BR");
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
			<h2>Não consegui comparar a cesta inteira em {resultado.cidade}</h2>
			{semPreco.length > 0 && (
				<p>Não encontrei preço compatível para {lista.format(semPreco)}.</p>
			)}
			{semUnidade.length > 0 && (
				<p>Encontrei cotações para {lista.format(semUnidade)}, mas não consegui calcular as quantidades pedidas com segurança.</p>
			)}
			{falhas.length > 0 && (
				<p>A consulta de preços falhou para {lista.format(falhas)}. Tente novamente.</p>
			)}
			{verificacao.length > 0 && (
				<p>O portal exigiu confirmação humana antes de concluir a busca para {lista.format(verificacao)}.</p>
			)}
			{pendentes.length > 0 && (
				<p>A consulta não foi concluída para {lista.format(pendentes)}. Tente novamente.</p>
			)}
			{resultado.faltantes.length === 0 && (
				<p>Encontrei preços para todos os itens, mas as lojas consultadas não cobrem a cesta no limite escolhido.</p>
			)}
		</header>
		{!!resultado.confirmados?.length && (
			<section className={estilos.compras} aria-label="Preços confirmados por item">
				<h3>Preços confirmados por item</h3>
				<ListaPlano linhas={resultado.confirmados} resultado={resultado} />
			</section>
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
								<summary>Fonte, data e lote</summary>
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
							<strong>{linha.produto}</strong>
							{linha.marca && <p>{linha.marca}</p>}
							<dl className={estilos.medidasCompra}>
								<div><dt>Pedido</dt><dd>{linha.solicitado}</dd></div>
								<div><dt>O que levar</dt><dd>{linha.formatoVenda === "kg"
									? linha.comprado
									: `${linha.embalagens} × ${linha.embalagem}${linha.comprado ? ` (${linha.comprado} no total)` : ""}`}</dd></div>
								<div><dt>Preço por {linha.formatoVenda}</dt><dd>{reais(linha.preco)}</dd></div>
								<div><dt>Subtotal do item</dt><dd>{reais(linha.subtotal)}</dd></div>
							</dl>
							<details className={estilos.proveniencia}>
								<summary>Fonte, data e lote</summary>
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
}: {
	resultado: Resultado;
	historico: boolean;
}) {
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
		return <SemPlano resultado={resultado} historico={historico} />;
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
