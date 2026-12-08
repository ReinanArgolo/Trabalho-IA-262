export type Cidade = "Itabuna" | "Ilhéus";
export type Unidade = "kg" | "g" | "L" | "mL" | "un" | "pct";
export type UnidadeConteudo = Exclude<Unidade, "pct">;
export type RegraMarca = "livre" | "preferida" | "obrigatoria";

export interface Item {
	id: number;
	nome: string;
	quantidade: string;
	unidade: Unidade | "";
	variante?: string;
	tipoEmbalagem?: string;
	conteudoEmbalagem?: { quantidade: string; unidade: UnidadeConteudo | "" };
	gtin?: string;
	termosBusca?: string[];
	regraMarca: RegraMarca;
	marca: string;
}

export interface Cesta {
	cidade: Cidade | null;
	itens: Item[];
	limite: 1 | 2;
	deslocamento: string;
	orcamento: string;
	demonstracao?: boolean;
}

export interface LinhaCompra {
	itemId: number;
	produto: string;
	marca: string;
	solicitado: string;
	comprado: string;
	embalagens: number | null;
	embalagem: string;
	formatoVenda: "kg" | "embalagem";
	preco: number;
	subtotal: number;
	filial: string;
	filialId: string;
	endereco?: string;
	fonte: string | null;
	data: string | null;
	lote: string | null;
	registro?: number;
	historico: boolean;
}

export interface Plano {
	lojas: 1 | 2;
	produtos: number;
	deslocamento: number | null;
	total: number | null;
	linhas: LinhaCompra[];
}

export interface Resultado {
	cidade: Cidade;
	lote: string | null;
	data: string | null;
	tipo: "real" | "simulado";
	atualizacoes?: Atualizacao[];
	perfis?: PerfilFilial[];
	ajuste?: {
		status: string;
		plano: {
			total_centavos: number;
			linhas: LinhaCompra[];
			trocas: { produto: string; de: string; para: string }[];
		} | null;
		excesso_minimo_centavos?: number;
		alternativa_condicional: {
			taxa_maxima_centavos: number;
			subtotal_centavos: number;
			linhas: LinhaCompra[];
			trocas: { produto: string; de: string; para: string }[];
		} | null;
	};
	planos: Plano[];
	confirmados?: LinhaCompra[];
	outrasMarcas?: { produto: string; marca_pedida: string; marcas_disponiveis: string[] }[];
	historicoStatus?: string;
	parcial?: {
		ranking: { filial: string; endereco?: string; cobertos: number; subtotal_centavos: number }[];
		compras: LinhaCompra[];
		substituicoes: { linha: LinhaCompra; produto: string; variante?: string; marca: string }[];
	};
	observacoesPorItem?: {
		termo: string;
		ofertas: {
			descricao: string;
			filial: string;
			endereco: string;
			preco_centavos: number;
			formato_venda: string;
			fonte: string;
			observado_em: string;
			lote_id: string;
			registro_csv: number;
			source_type?: "historical";
		}[];
	}[];
	faltantes: { nome: string; pedido: string; termo: string }[];
	porFilial: { filial: string; faltantes: string[] }[];
	orcamento: number | null;
}

export interface Atualizacao {
	id: string | null;
	termo: string;
	status: string;
	lote?: string;
	catalogadas?: number;
	observacoes?: number;
	houve_observacoes?: boolean;
	motivo?: string;
}

export interface PerfilFilial {
	filial_id: string;
	filial: string;
	endereco: string;
	cluster: number;
	indice_preco_medio: number;
	cobertura_itens: number;
}

export function resumirPlanos(planos: Plano[]) {
	const uma = planos.find(({ lojas }) => lojas === 1);
	const duas = planos.find(({ lojas }) => lojas === 2);
	const menor = [...planos].sort(
		(a, b) => (a.total ?? Infinity) - (b.total ?? Infinity),
	)[0];
	const empate = Boolean(uma && duas && uma.total === duas.total);
	const pendente =
		duas?.total === null && (!uma || duas.produtos < uma.produtos);
	const economiaBruta = uma && duas ? uma.produtos - duas.produtos : null;
	return { uma, duas, menor, empate, pendente, economiaBruta };
}

const moeda = new Intl.NumberFormat("pt-BR", {
	style: "currency",
	currency: "BRL",
});
export const reais = (centavos: number) => moeda.format(centavos / 100);

export function centavos(valor: string) {
	if (!/^\d{1,6}(?:[,.]\d{1,2})?$/.test(valor.trim())) return null;
	const [inteiro, decimal = ""] = valor.trim().split(/[,.]/);
	return Number(inteiro) * 100 + Number(decimal.padEnd(2, "0"));
}

const unidades: Record<Unidade, [string, number]> = {
	kg: ["massa", 1000],
	g: ["massa", 1],
	L: ["volume", 1000],
	mL: ["volume", 1],
	un: ["unidade", 1],
	pct: ["pacote", 1],
};

export function medida(quantidade: string, unidade: Unidade) {
	if (!/^\d{1,6}(?:[,.]\d{1,3})?$/.test(quantidade.trim())) return null;
	const [tipo, fator] = unidades[unidade];
	const [inteiro, decimal = ""] = quantidade.trim().split(/[,.]/);
	const milInesimos = Number(inteiro) * 1000 + Number(decimal.padEnd(3, "0"));
	const base = (milInesimos * fator) / 1000;
	return Number.isSafeInteger(base) && base > 0 ? { tipo, base } : null;
}

export const nomesProdutos = [
	"Leite integral UHT",
	"Feijão carioca",
	"Macarrão",
	"Filé de peito de frango congelado",
	"Arroz branco",
	"Café tradicional",
];

export const exemplo =
	"2 L de leite, 1 kg de feijão, 500 g de macarrão e 1 kg de filé de peito de frango congelado";
