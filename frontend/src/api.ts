import {
	type Atualizacao,
	type Cesta,
	centavos,
	type Cidade,
	type Item,
	type PerfilFilial,
	type Plano,
	type RegraMarca,
	type Resultado,
	type Unidade,
	type UnidadeConteudo,
} from "./cesta";

type ItemServidor = {
	produto: string;
	quantidade: string | null;
	unidade: Unidade | null;
	marca: string | null;
	regra_marca: RegraMarca | null;
	variante: string | null;
	tipo_embalagem?: string | null;
	conteudo_embalagem?: { quantidade: string; unidade: UnidadeConteudo } | null;
	gtin: string | null;
	termos_busca?: string[];
};

type CestaServidor = {
	cidade: Cidade | null;
	itens: ItemServidor[];
	orcamento_centavos: number | null;
	taxa_centavos: number | null;
	limite_filiais: 1 | 2;
};

type CompraServidor = {
	produto: string;
	variante?: string;
	tipo_embalagem?: string | null;
	marca: string | null;
	descricao?: string;
	quantidade: string | number | null;
	unidade: Unidade | null;
	embalagens: number | null;
	comprado?: number;
	unidade_base?: Unidade;
	formato_venda?: "kg" | "embalagem";
	preco_centavos: number;
	subtotal_centavos: number;
	filial: string;
	filial_id?: string | number;
	endereco?: string;
	fonte?: string;
	observado_em?: string;
	lote_id?: string;
	registro_csv?: number;
	source_type?: "historical";
};

type PlanoServidor = {
	subtotal_centavos: number;
	taxa_centavos: number | null;
	total_centavos: number | null;
	compras: CompraServidor[];
};

type ResultadoServidor = {
	situacao_cobertura?: "completa" | "itens_sem_preco" | "limite_filiais";
	outras_marcas?: Resultado["outrasMarcas"];
	historico_status?: string;
	parcial?: {
		ranking: NonNullable<Resultado["parcial"]>["ranking"];
		compras: { indice: number; compra: CompraServidor }[];
		substituicoes: { indice: number; compra: CompraServidor }[];
	} | null;
	ofertas_parciais?: { indice: number; compra: CompraServidor }[];
	precos_encontrados?: Resultado["observacoesPorItem"];
	perfis_filiais?: PerfilFilial[];
	cidade: Cidade;
	origem: {
		lote_id: string | null;
		tipo: "real" | "simulado";
		fonte: string | null;
		data: string | null;
	};
	planos: Partial<Record<"1" | "2", PlanoServidor>>;
	sem_oferta: {
		produto: string;
		variante?: string;
		marca?: string;
		gtin?: string;
		termo_busca?: string;
		tipo_embalagem?: string;
		conteudo_embalagem?: ItemServidor["conteudo_embalagem"];
		quantidade: string;
		unidade: Unidade;
	}[];
	cobertura: { filial: string; endereco: string; faltantes: { produto: string }[] }[];
	ajuste?: {
		status: string;
		plano: { total_centavos: number; compras: CompraServidor[]; trocas: { produto: string; de: string; para: string }[] } | null;
		excesso_minimo_centavos?: number;
		alternativa_condicional: {
			taxa_maxima_centavos: number;
			subtotal_centavos: number;
			compras: CompraServidor[];
			trocas: { produto: string; de: string; para: string }[];
		} | null;
	};
};

type Turno = {
	id: string;
	cesta: CestaServidor;
	cesta_alterada: boolean;
	resposta: string;
	pendencia: string | null;
	resultado: ResultadoServidor | null;
	atualizacoes?: Atualizacao[];
};

function serializar(cesta: Cesta) {
	return {
		cidade: cesta.cidade,
		itens: cesta.itens.filter((item) => item.nome.trim()).map((item) => ({
			produto: item.nome.trim(),
			quantidade: item.quantidade.trim() || null,
			unidade: item.unidade || null,
			marca: item.regraMarca === "livre" ? null : item.marca.trim() || null,
			regra_marca: item.regraMarca,
			variante: item.variante || null,
			tipo_embalagem: item.tipoEmbalagem?.trim() || null,
			conteudo_embalagem: item.conteudoEmbalagem?.quantidade.trim() && item.conteudoEmbalagem.unidade
				? { ...item.conteudoEmbalagem, quantidade: item.conteudoEmbalagem.quantidade.trim() }
				: null,
			gtin: item.gtin || null,
			termos_busca: item.termosBusca ?? [],
		})),
		orcamento_centavos: centavos(cesta.orcamento),
		taxa_centavos: centavos(cesta.deslocamento),
		limite_filiais: cesta.limite,
	};
}

const decimal = (valor: number | null) =>
	valor === null ? "" : (valor / 100).toFixed(2).replace(".", ",");

export function receberCesta(cesta: CestaServidor, novoId: () => number): Cesta {
	return {
		cidade: cesta.cidade,
		itens: cesta.itens.map((item): Item => ({
			id: novoId(),
			nome: item.produto,
			quantidade: item.quantidade ?? "",
			unidade: item.unidade ?? "",
			marca: item.marca ?? "",
			regraMarca: item.regra_marca ?? (item.marca ? "obrigatoria" : "livre"),
			variante: item.variante ?? undefined,
			tipoEmbalagem: item.tipo_embalagem ?? undefined,
			conteudoEmbalagem: item.conteudo_embalagem ?? undefined,
			gtin: item.gtin ?? undefined,
			termosBusca: item.termos_busca,
		})),
		limite: cesta.limite_filiais,
		deslocamento: decimal(cesta.taxa_centavos),
		orcamento: decimal(cesta.orcamento_centavos),
	};
}

const filial = (nome: string, endereco?: string) =>
	endereco ? `${nome} — ${endereco}` : nome;

function medidaComprada(quantidade?: number, unidade?: Unidade) {
	if (quantidade === undefined || !unidade) return "";
	if (quantidade >= 1000 && (unidade === "g" || unidade === "mL")) {
		return `${(quantidade / 1000).toLocaleString("pt-BR")} ${unidade === "g" ? "kg" : "L"}`;
	}
	return `${quantidade.toLocaleString("pt-BR")} ${unidade}`;
}

export function receberResultado(dados: ResultadoServidor, cesta: Cesta): Resultado {
	const linhaCompra = (compra: CompraServidor, indice: number) => {
			const item = cesta.itens[indice];
			return {
				itemId: item.id,
				produto: [compra.produto, compra.variante].filter(Boolean).join(" "),
				marca: compra.marca ?? "",
				solicitado: [item.quantidade, item.unidade === "pct"
					? (Number(item.quantidade) === 1 ? "embalagem" : "embalagens") : item.unidade,
				item.tipoEmbalagem ? `(${item.tipoEmbalagem})` : ""].filter(Boolean).join(" "),
				comprado: medidaComprada(compra.comprado, compra.unidade_base),
				embalagem: compra.quantidade === null ? "" : [
					compra.tipo_embalagem, `${compra.quantidade} ${compra.unidade}`,
				].filter(Boolean).join(" · "),
				embalagens: compra.embalagens,
				formatoVenda: compra.formato_venda ?? "embalagem",
				preco: compra.preco_centavos,
				subtotal: compra.subtotal_centavos,
				filial: compra.filial,
				filialId: String(compra.filial_id ?? filial(compra.filial, compra.endereco)),
				endereco: compra.endereco,
				fonte: compra.fonte ?? dados.origem.fonte,
				data: compra.observado_em ?? dados.origem.data,
				registro: compra.registro_csv,
				lote: compra.lote_id ?? dados.origem.lote_id,
				historico: compra.source_type === "historical",
			};
	};
	const linhasCompra = (compras: CompraServidor[]) => compras.map(linhaCompra);
	const planos: Plano[] = [];
	for (const lojas of [1, 2] as const) {
		const plano = dados.planos[lojas];
		if (!plano) continue;
		planos.push({
			lojas,
			produtos: plano.subtotal_centavos,
			deslocamento: plano.taxa_centavos,
			total: plano.total_centavos,
			linhas: linhasCompra(plano.compras),
		});
	}
	const alternativa = dados.ajuste?.alternativa_condicional;
	return {
		cidade: dados.cidade,
		lote: dados.origem.lote_id,
		data: dados.origem.data,
		tipo: dados.origem.tipo,
		perfis: dados.perfis_filiais,
		planos,
		confirmados: dados.ofertas_parciais?.map(({ compra, indice }) => linhaCompra(compra, indice)),
		outrasMarcas: dados.outras_marcas,
		historicoStatus: dados.historico_status,
		parcial: dados.parcial ? {
			ranking: dados.parcial.ranking,
			compras: dados.parcial.compras.map(({ compra, indice }) => linhaCompra(compra, indice)),
			substituicoes: dados.parcial.substituicoes.map(({ compra, indice }) => ({
				linha: linhaCompra(compra, indice),
				produto: compra.produto,
				variante: compra.variante,
				marca: compra.marca ?? "",
			})),
		} : undefined,
		observacoesPorItem: dados.precos_encontrados,
		faltantes: dados.sem_oferta.map((
			{ produto, variante, marca, gtin, termo_busca, quantidade, unidade, tipo_embalagem, conteudo_embalagem },
		) => {
			const nome = [produto, variante, marca].filter(Boolean).join(" ");
			const valor = Number(quantidade);
			const medida = valor.toLocaleString("pt-BR");
			const rotulo = unidade === "pct" ? (valor === 1 ? "embalagem" : "embalagens") : unidade;
			const detalhe = [tipo_embalagem, conteudo_embalagem
				? `${conteudo_embalagem.quantidade} ${conteudo_embalagem.unidade} por embalagem` : ""]
				.filter(Boolean).join(" · ");
			const pedido = `${medida} ${rotulo} de ${nome}${detalhe ? ` (${detalhe})` : ""}`;
			return { nome, pedido, termo: termo_busca || gtin || nome };
		}),
		porFilial: dados.cobertura.map((linha) => ({
			filial: filial(linha.filial, linha.endereco),
			faltantes: linha.faltantes.map(({ produto }) => produto),
		})),
		orcamento: centavos(cesta.orcamento),
		ajuste: dados.ajuste && {
			...dados.ajuste,
			alternativa_condicional: alternativa ? {
				taxa_maxima_centavos: alternativa.taxa_maxima_centavos,
				subtotal_centavos: alternativa.subtotal_centavos,
				trocas: alternativa.trocas,
				linhas: linhasCompra(alternativa.compras),
			} : null,
			plano: dados.ajuste.plano && {
				total_centavos: dados.ajuste.plano.total_centavos,
				trocas: dados.ajuste.plano.trocas,
				linhas: linhasCompra(dados.ajuste.plano.compras),
			},
		},
	};
}

export async function consultar(
	cesta: Cesta,
	mensagem?: string,
	signal?: AbortSignal,
	atualizar = true,
	usarHistorico = false,
): Promise<Turno> {
	const dados = serializar(cesta);
	const parametros = new URLSearchParams();
	if (!mensagem) parametros.set("atualizar", String(atualizar));
	if (!mensagem && usarHistorico) parametros.set("usar_historico", "true");
	if (cesta.demonstracao) parametros.set("simulado", "true");
	const base = mensagem ? "/api/chat" : "/api/comparar";
	const rota = parametros.size ? `${base}?${parametros}` : base;
	const resposta = await fetch(rota, {
		method: "POST",
		headers: { "Content-Type": "application/json" },
		body: JSON.stringify(mensagem ? { cesta: dados, mensagem } : dados),
		signal,
	});
	if (!resposta.ok) throw new Error(`Falha na consulta (HTTP ${resposta.status}).`);
	return resposta.json();
}

export async function consultarAtualizacoes(ids: string[]): Promise<Atualizacao[]> {
	const parametros = new URLSearchParams({ ids: ids.join(",") });
	const resposta = await fetch(`/api/atualizacoes?${parametros}`, {
		signal: AbortSignal.timeout(12_000),
	});
	if (!resposta.ok) throw new Error(`Falha ao acompanhar a coleta (HTTP ${resposta.status}).`);
	return resposta.json();
}
