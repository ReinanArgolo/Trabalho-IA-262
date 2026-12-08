import { type FormEvent, useEffect, useRef, useState } from "react";
import {
	type Atualizacao,
	type Cesta,
	centavos,
	type Cidade,
	exemplo,
	type Item,
	medida,
	nomesProdutos,
	reais,
	type RegraMarca,
	type Resultado,
	type Unidade,
	type UnidadeConteudo,
} from "./cesta";
import { consultar, consultarAtualizacoes, receberCesta, receberResultado } from "./api";
import { PreviaCesta } from "./PreviaCesta";
import { ResultadoCompra } from "./ResultadoCompra";
import estilos from "./App.module.css";

const cidades: Cidade[] = ["Itabuna", "Ilhéus"];

const taxasDemonstracao = ["0,00", "3,00", "7,00"] as const;

const exemplosDeCompra = [
	{
		descricao: `Quero ${exemplo} em Itabuna.`,
		rotulo: "Compare uma e duas lojas",
	},
	{
		descricao: "Quero 2 kg de arroz e 500 g de café em Itabuna. Tenho até R$ 31 e meu deslocamento custa R$ 0.",
		rotulo: "Veja se cabe no orçamento",
	},
	{
		descricao: "Quero 1 kg de feijão e 500 g de café em uma loja só, em Itabuna.",
		rotulo: "Encontre uma única loja",
	},
] as const;

const inicial: Cesta = {
	cidade: null,
	itens: [],
	limite: 2,
	deslocamento: "",
	orcamento: "",
};

interface Pendencia {
	campo: string;
	mensagem: string;
}

function verificar(cesta: Cesta): Pendencia | null {
	if (!cesta.cidade)
		return {
			campo: "cidade-cesta",
			mensagem: "Escolha Ilhéus ou Itabuna.",
		};
	for (const item of cesta.itens) {
		if (!item.nome.trim())
			return {
				campo: `nome-${item.id}`,
				mensagem: "Informe o nome do produto.",
			};
		if (!item.unidade || !medida(item.quantidade, item.unidade)) {
			return {
				campo: `quantidade-${item.id}`,
				mensagem: `Informe uma quantidade válida para ${item.nome}.`,
			};
		}
		const conteudo = item.conteudoEmbalagem;
		if ((conteudo?.quantidade.trim() || conteudo?.unidade)
			&& (!conteudo.unidade || !medida(conteudo.quantidade, conteudo.unidade))) {
			return {
				campo: `conteudo-${item.id}`,
				mensagem: `Informe uma quantidade e unidade válidas por embalagem para ${item.nome}.`,
			};
		}
		if (item.regraMarca !== "livre" && !item.marca.trim()) {
			return {
				campo: `marca-${item.id}`,
				mensagem: `Informe a marca de ${item.nome}.`,
			};
		}
	}
	if (
		cesta.limite === 2 &&
		cesta.deslocamento.trim() &&
		centavos(cesta.deslocamento) === null
	) {
		return {
			campo: "deslocamento",
			mensagem: "Informe um deslocamento válido, como 7,00.",
		};
	}
	if (cesta.orcamento.trim() && centavos(cesta.orcamento) === null) {
		return {
			campo: "orcamento",
			mensagem: "Informe um orçamento válido, como 50,00.",
		};
	}
	return null;
}

function LinhaItem({
	item,
	alterar,
	remover,
	pendencia,
}: {
	item: Item;
	alterar: (patch: Partial<Item>) => void;
	remover: () => void;
	pendencia: Pendencia | null;
}) {
	const [marcaAberta, abrirMarca] = useState(false);
	const [embalagemAberta, abrirEmbalagem] = useState(false);
	const campoMarca = marcaAberta || item.regraMarca !== "livre";
	const conteudo = item.conteudoEmbalagem ?? { quantidade: "", unidade: "" };
	const campoEmbalagem = embalagemAberta || item.tipoEmbalagem || conteudo.quantidade || conteudo.unidade;
	const rotulo = item.nome || "novo item";

	function acessibilidade(id: string) {
		return pendencia?.campo === id && pendencia.mensagem
			? { "aria-invalid": true as const, "aria-describedby": "pendencia" }
			: {};
	}

	return (
		<li className={estilos.item}>
			<div className={estilos.linhaItem}>
				<label className={estilos.campoProduto}>
					Produto
					<input
						id={`nome-${item.id}`}
						aria-label={`Produto: ${rotulo}`}
						placeholder="Nome do produto"
						list="catalogo-demo"
						value={item.nome}
						onChange={(evento) => alterar({ nome: evento.target.value })}
						{...acessibilidade(`nome-${item.id}`)}
					/>
				</label>
				<label>
					Quantidade
					<input
						id={`quantidade-${item.id}`}
						aria-label={`Quantidade: ${rotulo}`}
						placeholder="Ex.: 2"
						inputMode="decimal"
						value={item.quantidade}
						onChange={(evento) => alterar({ quantidade: evento.target.value })}
						{...acessibilidade(`quantidade-${item.id}`)}
					/>
				</label>
				<label>
					Unidade
					<select
						aria-label={`Unidade: ${rotulo}`}
						value={item.unidade}
						onChange={(evento) =>
							alterar({ unidade: evento.target.value as Unidade | "" })
						}
					>
						<option value="">Selecione</option>
						<option value="kg">kg</option>
						<option value="g">g</option>
						<option value="L">L</option>
						<option value="mL">mL</option>
						<option value="un">un.</option>
						<option value="pct">pacote</option>
					</select>
				</label>
			</div>
			{campoEmbalagem && (
				<div className={estilos.linhaMarca}>
					<label>
						Tipo de embalagem
						<input
							aria-label={`Tipo de embalagem: ${rotulo}`}
							placeholder="Ex.: lata ou sachê"
							maxLength={150}
							value={item.tipoEmbalagem ?? ""}
							onChange={(evento) => alterar({ tipoEmbalagem: evento.target.value })}
						/>
					</label>
					<label>
						Quantidade por embalagem
						<input
							id={`conteudo-${item.id}`}
							inputMode="decimal"
							placeholder="Ex.: 370"
							value={conteudo.quantidade}
							onChange={(evento) => alterar({
								conteudoEmbalagem: { ...conteudo, quantidade: evento.target.value },
							})}
							{...acessibilidade(`conteudo-${item.id}`)}
						/>
					</label>
					<label>
						Unidade da embalagem
						<select
							value={conteudo.unidade}
							onChange={(evento) => alterar({
								conteudoEmbalagem: { ...conteudo, unidade: evento.target.value as UnidadeConteudo | "" },
							})}
						>
							<option value="">Selecione</option>
							<option value="g">g</option>
							<option value="kg">kg</option>
							<option value="mL">mL</option>
							<option value="L">L</option>
							<option value="un">un.</option>
						</select>
					</label>
				</div>
			)}
			{campoMarca && (
				<div className={estilos.linhaMarca}>
					<label>
						Preferência de marca
						<select
							aria-label={`Regra de marca: ${rotulo}`}
							value={item.regraMarca}
							onChange={(evento) =>
								alterar({ regraMarca: evento.target.value as RegraMarca })
							}
						>
							<option value="livre">Qualquer marca</option>
							<option value="preferida">Marca preferida</option>
							<option value="obrigatoria">Marca obrigatória</option>
						</select>
					</label>
					{item.regraMarca !== "livre" && (
						<label>
							Nome da marca
							<input
								id={`marca-${item.id}`}
								aria-label={`Marca: ${rotulo}`}
								value={item.marca}
								onChange={(evento) => alterar({ marca: evento.target.value })}
								{...acessibilidade(`marca-${item.id}`)}
							/>
						</label>
					)}
				</div>
			)}
			<div className={estilos.acoesItem}>
				{!campoEmbalagem && (
					<button type="button" className={estilos.textoBotao} onClick={() => abrirEmbalagem(true)}>
						Especificar embalagem
					</button>
				)}
				{!campoMarca && (
					<button
						type="button"
						className={estilos.marcaBotao}
						onClick={() => abrirMarca(true)}
					>
						Definir marca
					</button>
				)}
				<button
					type="button"
					aria-label={`Remover ${rotulo}`}
					className={estilos.remover}
					onClick={remover}
				>
					Remover
				</button>
			</div>
		</li>
	);
}

function Condicoes({
	cesta,
	alterar,
	pendencia,
}: {
	cesta: Cesta;
	alterar: (patch: Partial<Cesta>) => void;
	pendencia: Pendencia | null;
}) {
	return (
		<details
			id="condicoes-cesta"
			className={estilos.condicoes}
			open={
				["orcamento", "deslocamento", "cidade-cesta"].includes(pendencia?.campo ?? "")
					? true
					: undefined
			}
		>
			<summary>
				Condições da compra{" "}
				<span>{cesta.limite === 1 ? "1 loja" : "Até 2 lojas"}</span>
			</summary>
			<div className={estilos.camposCondicoes}>
				<label>
					Cidade
					<select
						id="cidade-cesta"
						value={cesta.cidade ?? ""}
						onChange={(evento) =>
							alterar({ cidade: (evento.target.value || null) as Cidade | null })
						}
					>
						<option value="">Selecione</option>
						{cidades.map((cidade) => (
							<option value={cidade} key={cidade}>{cidade}</option>
						))}
					</select>
				</label>
				<label>
					Limite de lojas
					<select
						id="limite-lojas"
						value={cesta.limite}
						onChange={(evento) =>
							alterar({ limite: Number(evento.target.value) as 1 | 2 })
						}
					>
						<option value={1}>Só uma loja</option>
						<option value={2}>Até duas lojas</option>
					</select>
				</label>
				<label>
					Orçamento (R$)
					<input
						id="orcamento"
						inputMode="decimal"
						placeholder="Opcional"
						value={cesta.orcamento}
						aria-invalid={pendencia?.campo === "orcamento"}
						onChange={(evento) => alterar({ orcamento: evento.target.value })}
					/>
				</label>
				{cesta.limite === 2 && (
					<label>
						Deslocamento extra (R$)
						<input
							id="deslocamento"
							inputMode="decimal"
							placeholder="Se souber"
							value={cesta.deslocamento}
							aria-invalid={pendencia?.campo === "deslocamento"}
							onChange={(evento) =>
								alterar({ deslocamento: evento.target.value })
							}
						/>
					</label>
				)}
			</div>
		</details>
	);
}

type ConteudoMensagem =
	| {
			papel: "pessoa" | "assistente";
			texto: string;
	  }
	| {
			papel: "resultado";
			resultado: Resultado;
			versao: number;
	  };
type Mensagem = ConteudoMensagem & { id: number };
type AcaoParcial = "comparar_encontrados" | "substituir_similar" | "manter_pendentes";
const textosAcaoParcial: Record<AcaoParcial, string> = {
	comparar_encontrados: "Comparar só os itens encontrados",
	substituir_similar: "Substituir por similar mais barato",
	manter_pendentes: "Manter na lista sem preço",
};

function buscaAtiva(busca: Atualizacao) {
	return busca.status === "pendente" || busca.status === "em_coleta";
}

function buscaComPrecos(busca: Atualizacao) {
	return busca.houve_observacoes || busca.status === "coletado" || busca.status === "encontrado";
}

export function App() {
	const [cesta, setCesta] = useState<Cesta>(inicial);
	const [mensagem, setMensagem] = useState("");
	const [pendencia, setPendencia] = useState<Pendencia | null>(null);
	const [conversa, setConversa] = useState<Mensagem[]>([]);
	const [versao, setVersao] = useState(0);
	const [falha, setFalha] = useState(false);
	const [consultando, setConsultando] = useState(false);
	const [cestaAberta, setCestaAberta] = useState(false);
	const proximoId = useRef(1);
	const proximaMensagem = useRef(1);
	const revisao = useRef(0);

	const modal = useRef<HTMLDialogElement>(null);
	const exploracao = useRef<HTMLDialogElement>(null);
	const entrada = useRef<HTMLTextAreaElement>(null);
	const ultimaMensagem = useRef<HTMLLIElement>(null);

	useEffect(() => {
		if (conversa.length)
			ultimaMensagem.current?.scrollIntoView({ block: "start" });
	}, [conversa]);

	useEffect(() => {
		if (pendencia && modal.current?.open) {
			document.getElementById(pendencia.campo)?.focus();
		}
	}, [pendencia]);

	function abrirCesta() {
		modal.current?.showModal();
		setCestaAberta(true);
		if (pendencia) document.getElementById(pendencia.campo)?.focus();
	}

	function anexar(...itens: ConteudoMensagem[]) {
		const mensagens = itens.map((item) => ({
			...item,
			id: proximaMensagem.current++,
		}));
		setConversa((atual) => [...atual, ...mensagens]);
		return mensagens[0]?.id;
	}

	function responder(texto: string) {
		anexar({ papel: "assistente", texto });
	}

	function alterar(patch: Partial<Cesta>) {
		revisao.current++;
		setCesta((atual) => ({ ...atual, ...patch }));
		setPendencia(null);
		setVersao((atual) => atual + 1);
		setFalha(false);
		setConsultando(false);
	}

	function abrirExemplo(descricao: string) {
		if (consultando) return;
		const cestaDemo = { ...inicial, demonstracao: true };
		alterar(cestaDemo);
		setMensagem("");
		void comparar(descricao, cestaDemo);
	}

	function testarDeslocamento(taxa: string) {
		void comparar(`Considere R$ ${taxa} de deslocamento.`);
	}

	function agirNaComparacao(acao: AcaoParcial, resultado: Resultado) {
		if (consultando) return;
		anexar({ papel: "pessoa", texto: textosAcaoParcial[acao] });
		if (acao === "manter_pendentes") {
			responder("Mantive os itens pendentes na sua lista. Eles não entram no subtotal parcial.");
			return;
		}
		let itens: Item[];
		if (acao === "comparar_encontrados") {
			const ids = new Set(resultado.confirmados?.map((linha) => linha.itemId));
			itens = cesta.itens.filter((item) => ids.has(item.id));
			if (!itens.length || itens.length === cesta.itens.length) {
				responder("Não há itens separados para recalcular nessa comparação.");
				return;
			}
		} else {
			const similares = resultado.parcial?.substituicoes ?? [];
			if (!similares.length) {
				responder("Não encontrei um similar com preço confirmado no mesmo mercado. Mantive a lista sem alterações.");
				return;
			}
			const porId = new Map(similares.map((similar) => [similar.linha.itemId, similar]));
			itens = cesta.itens.map((item) => {
				const similar = porId.get(item.id);
				return similar ? {
					...item, nome: similar.produto, variante: similar.variante,
					marca: similar.marca, regraMarca: "obrigatoria", gtin: undefined, termosBusca: undefined,
				} : item;
			});
		}
		const pedido = { ...cesta, itens };
		alterar({ itens });
		void comparar(undefined, pedido, true);
	}

	function sairDoExemplo() {
		alterar({ ...inicial, demonstracao: false });
		setConversa([]);
		setMensagem("");
		entrada.current?.focus({ preventScroll: true });
	}

	function editarCondicao(campo: string) {
		abrirCesta();
		const condicoes = document.getElementById("condicoes-cesta");
		if (condicoes instanceof HTMLDetailsElement) condicoes.open = true;
		document.getElementById(campo)?.focus();
	}

	function adicionar(evento: FormEvent<HTMLFormElement>) {
		evento.preventDefault();
		const texto = mensagem.trim();
		if (!texto || consultando) return;
		setMensagem("");
		void comparar(texto);
	}

	function adicionarManual() {
		const id = proximoId.current++;
		alterar({
			itens: [
				...cesta.itens,
				{
					id,
					nome: "",
					quantidade: "",
					unidade: "",
					marca: "",
					regraMarca: "livre",
				},
			],
		});
		setPendencia({ campo: `nome-${id}`, mensagem: "" });
	}

	async function acompanhar(buscas: Atualizacao[], requisicao: number) {
		const prazo = Date.now() + 5 * 60_000;
		while (buscas.some(buscaAtiva) && Date.now() < prazo) {
			await new Promise((continuar) => setTimeout(continuar, 3000));
			if (requisicao !== revisao.current) return;
			const ids = buscas.flatMap((busca) => busca.id && buscaAtiva(busca) ? [busca.id] : []);
			const estados = new Map(
				(await consultarAtualizacoes(ids)).map((busca) => [busca.id, busca]),
			);
			buscas = buscas.map((busca) => {
				if (!buscaAtiva(busca)) return busca;
				const estado = estados.get(busca.id);
				return estado ? { ...busca, ...estado } : { ...busca, status: "sem_status" };
			});
		}
		if (requisicao !== revisao.current) return;
		return buscas.map((busca) =>
			buscaAtiva(busca) ? { ...busca, status: "prazo_excedido" } : busca,
		);
	}

	async function comparar(texto?: string, pedido = cesta, usarHistorico = false) {
		if (consultando) return;
		if (texto) anexar({ papel: "pessoa", texto });
		if (!texto && pedido.itens.length === 0) {
			responder(
				"A cesta está vazia. Escreva o que você quer comprar primeiro.",
			);
			return;
		}
		const problema = texto ? null : verificar(pedido);
		if (problema) {
			setPendencia(problema);
			if (!modal.current?.open) {
				responder(`${problema.mensagem} Abra a cesta para ajustar.`);
			}
			return;
		}
		modal.current?.close();
		entrada.current?.focus({ preventScroll: true });
		const requisicao = ++revisao.current;
		let carregamento: number | undefined;
		setFalha(false);
		setConsultando(true);
		try {
			const turno = await consultar(pedido, texto, undefined, !usarHistorico, usarHistorico);
			if (requisicao !== revisao.current) return;
			const mudou = turno.cesta_alterada;
			const nova = mudou
				? { ...receberCesta(turno.cesta, () => proximoId.current++),
					demonstracao: pedido.demonstracao }
				: pedido;
			const versaoAtual = mudou || pedido !== cesta ? versao + 1 : versao;
			if (mudou) {
				setCesta(nova);
				setVersao(versaoAtual);
			}
			if (turno.resultado) {
				let dados = turno.resultado;
				let buscas = turno.atualizacoes ?? [];
				try {
					if (buscas.some(buscaAtiva)) {
						carregamento = anexar({
							papel: "resultado",
							resultado: { ...receberResultado(dados, nova), atualizacoes: buscas },
							versao: versaoAtual,
						});
						const concluidas = await acompanhar(buscas, requisicao);
						if (!concluidas) return;
						buscas = concluidas;
					}
				} catch (erro) {
					if (requisicao !== revisao.current) return;
					console.error("Atualização não concluída; preços já confirmados preservados.", {
						cidade: dados.cidade, id: turno.id, erro,
					});
					buscas = buscas.map((busca) => busca.motivo === "verificacao_portal"
						? busca : { ...busca, status: "atualizacao_indisponivel" });
				}
				const faltaPrecoReal = !usarHistorico && dados.origem.tipo === "real"
					&& !dados.planos["1"] && !dados.historico_status;
				if (faltaPrecoReal || buscas.some(buscaComPrecos)) {
					try {
						const recalculo = await consultar(nova, undefined, AbortSignal.timeout(20_000), false, faltaPrecoReal);
						if (requisicao !== revisao.current) return;
						if (!recalculo.resultado) throw new Error("A atualização não devolveu uma comparação.");
						dados = recalculo.resultado;
					} catch (erro) {
						if (requisicao !== revisao.current) return;
						console.error("Histórico ou recálculo indisponível.", { id: turno.id, erro });
						if (faltaPrecoReal) dados = { ...dados, historico_status: "indisponivel" };
					}
				}
				const final: ConteudoMensagem = {
					papel: "resultado",
					resultado: { ...receberResultado(dados, nova), atualizacoes: buscas },
					versao: versaoAtual,
				};
				if (carregamento === undefined) {
					anexar(final);
				} else {
					setConversa((atual) => atual.map((item) =>
						item.id === carregamento ? { ...final, id: item.id } : item,
					));
				}
			} else {
				responder(turno.resposta);
			}
		} catch (erro) {
			console.error("Falha ao consultar o serviço de cesta.", {
				cidade: pedido.cidade,
				erro,
			});
			if (requisicao === revisao.current) {
				setFalha(true);
				if (texto) {
					setMensagem(texto);
					responder(
						"Não consegui interpretar a mensagem agora. O texto e a cesta foram preservados. Tente enviar novamente ou abra a cesta para adicionar os itens manualmente.",
					);
				} else {
					responder("Não consegui comparar agora. Sua cesta foi preservada.");
				}
			}
		} finally {
			if (requisicao === revisao.current) setConsultando(false);
		}
	}

	const vazia = cesta.itens.length === 0;
	const conversaRecente = [...conversa].reverse();
	const ultimoResultado = conversaRecente.find((item) =>
		item.papel === "resultado" && item.versao === versao);
	const ultimoCard = conversaRecente.find((item) => item.papel === "resultado");
	const perfis = ultimoResultado?.papel === "resultado" ? ultimoResultado.resultado.perfis : undefined;
	const inicio = conversa.length === 0;
	const orcamento = centavos(cesta.orcamento);
	const deslocamento = centavos(cesta.deslocamento);
	const acaoComparar = consultando
		? "Comparando…"
		: falha
			? "Tentar novamente"
			: ultimoResultado?.papel === "resultado" && ultimoResultado.resultado.faltantes.length > 0
				? "Atualizar preços"
				: "Ver onde comprar";

	return (
		<div className={estilos.app} data-inicio={inicio}>
			<header className={estilos.cabecalho}>
				<div className={estilos.identidade}>
					<span className={estilos.marca} aria-hidden="true" />
					<div>
						<span>A Segunda Parada</span>
						<p className={estilos.subtituloMarca}>
							Planejador de compras · Sul da Bahia
						</p>
					</div>
				</div>
				<fieldset className={estilos.controlesTopo}>
					<legend className={estilos.somenteLeitor}>Cidade da compra</legend>
					{cidades.map((cidade) => (
						<label className={estilos.opcaoCidade} key={cidade}>
							<input
								className={estilos.somenteLeitor}
								type="radio"
								name="cidade"
								value={cidade}
								checked={cesta.cidade === cidade}
								onChange={() => alterar({ cidade })}
							/>
							<span>{cidade}</span>
						</label>
					))}
				</fieldset>
				<div className={estilos.acoesTopo}>
				{!!perfis?.length && (
					<button type="button" className={estilos.textoBotao}
						onClick={() => exploracao.current?.showModal()}>
						Explorar filiais
					</button>
				)}
				<button
					type="button"
					className={estilos.botaoCesta}
					aria-haspopup="dialog"
					aria-controls="modal-cesta"
					aria-label={`Abrir cesta: ${cesta.itens.length} ${cesta.itens.length === 1 ? "item" : "itens"}`}
					onClick={abrirCesta}
				>
					<span className={estilos.iconeCesta} aria-hidden="true" />
					<span
						key={cesta.itens.length}
						className={estilos.contagemCesta}
						data-com-itens={!vazia}
						aria-hidden="true"
					>
						{cesta.itens.length}
					</span>
				</button>
				</div>
			</header>
			<dialog ref={exploracao} className={estilos.painelPerfis} aria-labelledby="titulo-perfis">
				<h2 id="titulo-perfis">Perfis das filiais em {cesta.cidade}</h2>
				<p>Grupos K-Means por preços relativos e cobertura. Não são um ranking da cesta.</p>
				<ul>
					{perfis?.map((perfil) => (
						<li key={perfil.filial_id}>
							<strong>{perfil.filial}</strong>{perfil.endereco && ` — ${perfil.endereco}`}
							<p>Grupo {perfil.cluster + 1} · Índice {perfil.indice_preco_medio.toLocaleString("pt-BR")}
								{" "}· Cobertura {Math.round(perfil.cobertura_itens * 100)}%</p>
						</li>
					))}
				</ul>
				<form method="dialog"><button type="submit" className={estilos.primario}>Fechar</button></form>
			</dialog>

			<main className={estilos.principal}>
				<div className={estilos.editor}>
					{inicio ? (
						<section
							className={estilos.inicioCentral}
							aria-labelledby="titulo-inicio"
						>
							<header className={estilos.abertura}>
								<span
									className={`${estilos.marca} ${estilos.marcaInicio}`}
									aria-hidden="true"
								>
									<span className={estilos.iconeCesta} />
								</span>
								<p>O que você quer comprar?</p>
								<h1 id="titulo-inicio">O que você precisa comprar?</h1>
							</header>
							{vazia && (
								<div>
									<p className={estilos.legendaExemplos}>
										Exemplos em Itabuna com preços fictícios
									</p>
									<ul className={estilos.sugestoes} aria-label="Exemplos de comparação">
										{exemplosDeCompra.map((caso) => (
											<li key={caso.rotulo}>
												<button
													type="button"
													className={estilos.sugestao}
													disabled={consultando}
												onClick={() => abrirExemplo(caso.descricao)}
												>
													<strong>{caso.rotulo}</strong>
													<span>{caso.descricao}</span>
												</button>
											</li>
										))}
									</ul>
									{!cesta.demonstracao && (
										<p className={estilos.legendaExemplos}>
											<button
												type="button"
												className={estilos.textoBotao}
												disabled={consultando}
												onClick={() => {
													alterar({ demonstracao: true });
													entrada.current?.focus({ preventScroll: true });
												}}
											>
												Digitar com preços fictícios
											</button>
										</p>
									)}
								</div>
							)}
						</section>
					) : (
						<>
							<h1 className={estilos.somenteLeitor}>
								Conversa sobre sua compra
							</h1>
							<ol
								className={estilos.conversa}
								aria-label="Conversa sobre sua compra"
								aria-live="polite"
							>
								{conversa.map((item, indice) => (
									<li
										key={item.id}
										ref={
											indice === conversa.length - 1
												? ultimaMensagem
												: undefined
										}
										className={
											item.papel === "pessoa"
												? estilos.mensagemPessoa
												: estilos.mensagemAssistente
										}
									>
										{item.papel === "resultado" ? (
										item.id !== ultimoCard?.id ? (
											<p className={estilos.comparacaoAnterior}>Comparação anterior ocultada.</p>
										) : <ResultadoCompra
												resultado={item.resultado}
												historico={item.versao !== versao}
											aoRevisar={!consultando && ultimoResultado?.id === item.id ? abrirCesta : undefined}
											aoCompararConfirmados={!consultando && ultimoResultado?.id === item.id
												? () => agirNaComparacao("comparar_encontrados", item.resultado) : undefined}
											aoSubstituir={!consultando && ultimoResultado?.id === item.id
												? () => agirNaComparacao("substituir_similar", item.resultado) : undefined}
											aoManter={!consultando && ultimoResultado?.id === item.id
												? () => agirNaComparacao("manter_pendentes", item.resultado) : undefined}
											/>
										) : (
											<div className={estilos.balao}>
												<p className={estilos.autorMensagem}>
													{item.papel === "pessoa"
														? "Você"
														: "A Segunda Parada"}
												</p>
										<p>{item.papel === "assistente"
											? item.texto.replace(/^\s*(?:\d+\.\s+)?#{1,6}\s+/gm, "")
											: item.texto}</p>
											</div>
										)}
									</li>
								))}
							</ol>
						</>
					)}

					<div
						className={
							inicio ? estilos.compositorInicial : estilos.compositorFixo
						}
					>
						<form
							className={estilos.compositor}
							data-inicio={inicio}
							onSubmit={adicionar}
						>
							{cesta.demonstracao && (
								<div className={estilos.controlesDemonstracao}>
									<div className={estilos.cabecalhoDemonstracao}>
										<p>Exemplo com preços fictícios</p>
										<button type="button" className={estilos.textoBotao} onClick={sairDoExemplo}>
											Sair do exemplo
										</button>
									</div>
									{cesta.limite === 2 && !vazia && (
										<fieldset className={estilos.atalhosCompra} disabled={consultando}>
											<legend>Testar deslocamento</legend>
											{taxasDemonstracao.map((taxa) => (
												<button
													key={taxa}
													type="button"
													aria-pressed={deslocamento === centavos(taxa)}
													onClick={() => testarDeslocamento(taxa)}
												>
													R$ {taxa}
												</button>
											))}
										</fieldset>
									)}
								</div>
							)}
							<label htmlFor="lista" className={estilos.somenteLeitor}>
								Escreva sua lista de compras
							</label>
							<textarea
								id="lista"
								ref={entrada}
								value={mensagem}
								rows={1}
								placeholder={
									inicio
										? "Escreva sua lista como você fala no dia a dia (ex.: 2 L de leite, 1 kg de feijão...)"
										: "Adicione mais itens à conversa"
								}
								onChange={(evento) => setMensagem(evento.target.value)}
							/>
							<div className={estilos.acoesCompositor}>
								{inicio && (
									<fieldset className={estilos.atalhosCompra}>
										<legend className={estilos.somenteLeitor}>
											Condições da compra
										</legend>
										<button
											type="button"
											onClick={() => editarCondicao("limite-lojas")}
										>
											{cesta.limite === 1 ? "1 loja" : "Até 2 lojas"}
										</button>
										<button
											type="button"
											onClick={() => editarCondicao("orcamento")}
										>
											{orcamento === null
												? "Orçamento"
												: `Orçamento ${reais(orcamento)}`}
										</button>
										{cesta.limite === 2 && (
											<button
												type="button"
												onClick={() => editarCondicao("deslocamento")}
											>
												{deslocamento === null
													? "2ª parada"
													: `2ª parada ${reais(deslocamento)}`}
											</button>
										)}
									</fieldset>
								)}
								{!vazia && (
									<button
										type="button"
										className={
											mensagem.trim() ? estilos.secundario : estilos.primario
										}
										disabled={consultando}
										onClick={() => void comparar()}
									>
										{acaoComparar}
									</button>
								)}
								<button
									type="submit"
									className={estilos.primario}
									disabled={!mensagem.trim() || consultando}
								>
									{inicio ? "Montar cesta" : "Enviar"}
								</button>
							</div>
						</form>
						{inicio && (
							<p className={estilos.notaInicial}>
								As cidades são comparadas separadamente.
							</p>
						)}
					</div>
				</div>
			</main>

			<dialog
				id="modal-cesta"
				ref={modal}
				className={estilos.modalCesta}
				aria-labelledby="titulo-cesta"
				onClose={() => {
					if (!modal.current?.open) setCestaAberta(false);
				}}
			>
				<section className={estilos.cesta}>
					<header className={estilos.cabecalhoCesta}>
						<div>
							<h2 id="titulo-cesta">Sua cesta</h2>
							<p className={estilos.metadado}>
								{cesta.itens.length}{" "}
								{cesta.itens.length === 1 ? "item" : "itens"} ·{" "}
								{cesta.cidade ?? "Cidade não definida"}
							</p>
						</div>
						<button
							type="button"
							className={estilos.fecharCesta}
							aria-label="Fechar cesta"
							onClick={() => modal.current?.close()}
						>
							<span aria-hidden="true">×</span>
						</button>
					</header>
					<div className={estilos.corpoCesta}>
						<section
							className={estilos.edicaoCesta}
							aria-label="Ajustar itens e condições"
						>
							{vazia ? (
								<p className={estilos.metadado}>Ainda não há itens na cesta.</p>
							) : (
								<ul className={estilos.itens}>
									{cesta.itens.map((item) => (
										<LinhaItem
											key={item.id}
											item={item}
											pendencia={pendencia}
											alterar={(patch) =>
												alterar({
													itens: cesta.itens.map((atual) =>
														atual.id === item.id
															? { ...atual, ...patch }
															: atual,
													),
												})
											}
											remover={() =>
												alterar({
													itens: cesta.itens.filter(
														(atual) => atual.id !== item.id,
													),
												})
											}
										/>
									))}
								</ul>
							)}
							<datalist id="catalogo-demo">
								{nomesProdutos.map((nome) => (
									<option key={nome} value={nome} />
								))}
							</datalist>
							<button
								className={estilos.textoBotao}
								type="button"
								onClick={adicionarManual}
							>
								Adicionar item manualmente
							</button>
							<Condicoes
								cesta={cesta}
								alterar={alterar}
								pendencia={pendencia}
							/>
							{pendencia?.mensagem && (
								<p className={estilos.aviso} id="pendencia" role="alert">
									{pendencia.mensagem}
								</p>
							)}
						</section>
						{cestaAberta && (
							<PreviaCesta
								cesta={cesta}
								problema={verificar(cesta)?.mensagem}
								definirDeslocamento={(valor) =>
									alterar({ deslocamento: valor })
								}
							/>
						)}
					</div>
					<footer className={estilos.acoesComparar}>
						<button
							className={estilos.primario}
							type="button"
							disabled={vazia || consultando}
							onClick={() => void comparar()}
						>
							{consultando ? "Comparando…" : "Mostrar comparação no chat"}
						</button>
					</footer>
				</section>
			</dialog>
		</div>
	);
}
