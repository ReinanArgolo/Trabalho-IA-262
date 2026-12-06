import { useId, useState } from "react";
import { type Plano, reais, resumirPlanos, type Resultado } from "./cesta";
import estilos from "./App.module.css";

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

	let titulo = "Ainda não dá para comparar a cesta inteira";
	let valor: string | undefined;
	let explicacao = "Veja abaixo os itens que ficaram sem uma opção de compra.";
	if (pendente && duas) {
		titulo = "O deslocamento pode mudar a escolha";
		valor = uma ? undefined : reais(duas.produtos);
		explicacao = uma
			? `Dividir economiza ${reais(uma.produtos - duas.produtos)} em produtos. Com esse mesmo valor de deslocamento, os planos empatam.`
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
			{conhecido && !pendente && (
				<p className={estilos.destino}>
					{[...new Set(menor.linhas.map(({ filial }) => filial))].join(" + ")}
				</p>
			)}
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
	const filiais = [...new Set(linhas.map(({ filial }) => filial))];

	return filiais.map((filial) => (
		<section className={estilos.filial} key={filial}>
			<h3>
				{filial}{" "}
				{resultado.tipo === "simulado" && (
					<span className={estilos.metadado}>loja fictícia</span>
				)}
			</h3>
			<ul className={estilos.linhasCompra}>
				{linhas
					.filter((linha) => linha.filial === filial)
					.map((linha) => (
						<li key={linha.itemId}>
							<div>
								<strong>{linha.produto}</strong>
								<p>
									{linha.marca} · {linha.embalagens} × {linha.embalagem} ·{" "}
									{reais(linha.preco)} por embalagem
								</p>
								<details className={estilos.proveniencia}>
									<summary>Detalhes do preço</summary>
									<p>
										Solicitado: {linha.solicitado}. Fonte: {linha.fonte}. Data
										de referência: {linha.data}. Lote: {linha.lote}.
										{linha.registro !== undefined &&
											` Registro: ${linha.registro}.`}
									</p>
								</details>
							</div>
							<strong>{reais(linha.subtotal)}</strong>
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
	const selecionado = planos.find((plano) => plano.lojas === lojas);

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
			{recomendado && <ListaPlano linhas={recomendado.linhas} resultado={resultado} />}
			{resultado.semCatalogo > 0 && (
				<p className={estilos.aviso}>
					{resultado.semCatalogo} observações do lote não entraram no cálculo
					porque ainda não estão vinculadas ao catálogo.
				</p>
			)}
			{planos.length > 0 ? (
				<details className={estilos.detalhesResultado}>
					<summary>{recomendado?.trocas.length ? "Ver preços da cesta com as marcas originais" : "Ver preços e lista por loja"}</summary>
					<div className={estilos.conteudoDetalhes}>
						<section
							className={estilos.comparacao}
							aria-label="Opções completas"
						>
							{planos.map((plano) => (
								<section className={estilos.opcao} key={plano.lojas}>
									<h2>{descricao(plano)}</h2>
									<dl>
										<div>
											<dt>Produtos</dt>
											<dd>{reais(plano.produtos)}</dd>
										</div>
										<div>
											<dt>Segunda parada</dt>
											<dd>
												{plano.lojas === 1
													? "Não se aplica"
													: plano.deslocamento === null
														? "Não informado"
														: reais(plano.deslocamento)}
											</dd>
										</div>
										<div className={estilos.total}>
											<dt>Total</dt>
											<dd>
												{plano.total === null
													? "A calcular"
													: reais(plano.total)}
											</dd>
										</div>
									</dl>
								</section>
							))}
						</section>
						<section className={estilos.compras} aria-labelledby={tituloCompra}>
							<div className={estilos.tituloSecao}>
								<h2 id={tituloCompra}>O que comprar</h2>
								{planos.length > 1 && (
									<label className={estilos.seletorPlano}>
										<span className={estilos.somenteLeitor}>
											Plano para detalhar
										</span>
										<select
											value={lojas}
											onChange={(evento) =>
												selecionar(Number(evento.target.value) as 1 | 2)
											}
										>
											{planos.map((plano) => (
												<option key={plano.lojas} value={plano.lojas}>
													{descricao(plano)}
												</option>
											))}
										</select>
									</label>
								)}
							</div>
							{selecionado && (
								<ListaPlano linhas={selecionado.linhas} resultado={resultado} />
							)}
						</section>
					</div>
				</details>
			) : (
				<section className={estilos.compras}>
					<h2>{recomendado?.trocas.length ? "Indisponível com as marcas originais" : "Cobertura parcial"}</h2>
					{resultado.faltantes.length > 0 ? (
						<ul className={estilos.lacunas}>
							{resultado.faltantes.map(({ itemId, nome, motivo }) => (
								<li key={itemId}>
									<strong>{nome}</strong>
									<p>{motivo}</p>
								</li>
							))}
						</ul>
					) : (
						<ul className={estilos.lacunas}>
							{resultado.porFilial.map(({ filial, faltantes }) => (
								<li key={filial}>
									<strong>{filial}</strong>
									<p>
										Sem preço compatível: {faltantes.join(", ") || "nenhum"}.
									</p>
								</li>
							))}
						</ul>
					)}
				</section>
			)}
			<p className={estilos.rodapeResultado}>
				{resultado.tipo === "simulado"
					? "Preços fictícios para demonstração. Não representam ofertas nem estoque."
					: resultado.lote
						? `Preços observados no lote ${resultado.lote}; não confirmam estoque.`
						: "Nenhum lote real elegível foi encontrado para esta cidade."}
			</p>
		</div>
	);
}
