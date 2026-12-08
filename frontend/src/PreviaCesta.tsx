import { type FormEvent, useEffect, useState } from "react";
import {
	type Cesta,
	centavos,
	reais,
	resumirPlanos,
	type Resultado,
} from "./cesta";
import { consultar, receberResultado } from "./api";
import estilos from "./App.module.css";

const deslocamentos = [
	{ nome: "A pé", valor: "0,00" },
	{ nome: "Ônibus", valor: "7,00" },
	{ nome: "App", valor: "12,00" },
];

function AjusteDeslocamento({
	valor,
	definir,
}: {
	valor: string;
	definir: (valor: string) => void;
}) {
	const [erro, setErro] = useState(false);

	function recalcular(evento: FormEvent<HTMLFormElement>) {
		evento.preventDefault();
		const entrada = String(
			new FormData(evento.currentTarget).get("taxa") ?? "",
		).trim();
		if (entrada && centavos(entrada) === null) {
			setErro(true);
			return;
		}
		setErro(false);
		definir(entrada);
	}

	return (
		<div className={estilos.ajustePrevia}>
			<h4>Deslocamento até a segunda loja</h4>
			<p className={estilos.metadado}>
				Atalhos com valores ilustrativos. Use o seu custo real se souber.
			</p>
			<div className={estilos.taxasPrevia}>
				{deslocamentos.map((opcao) => (
					<button
						key={opcao.nome}
						type="button"
						className={estilos.secundario}
						aria-pressed={centavos(valor) === centavos(opcao.valor)}
						onClick={() => {
							setErro(false);
							definir(opcao.valor);
						}}
					>
						{opcao.nome} · R$ {opcao.valor}
					</button>
				))}
			</div>
			<form className={estilos.formTaxa} onSubmit={recalcular}>
				<label>
					Outro valor (R$)
					<input
						key={valor}
						name="taxa"
						inputMode="decimal"
						defaultValue={valor}
						placeholder="Ex.: 7,00"
						aria-invalid={erro}
						aria-describedby={erro ? "erro-taxa-previa" : undefined}
						onChange={() => setErro(false)}
					/>
				</label>
				<button className={estilos.primario} type="submit">
					Recalcular prévia
				</button>
				{erro && (
					<p className={estilos.aviso} id="erro-taxa-previa" role="alert">
						Informe um valor válido, como 7,00. Para deixar o custo em aberto,
						apague o valor.
					</p>
				)}
			</form>
		</div>
	);
}

function ResumoPrevia({ resultado }: { resultado: Resultado }) {
	const { uma, duas, menor, empate, pendente, economiaBruta } = resumirPlanos(
		resultado.planos,
	);
	const total = menor?.total ?? null;

	if (resultado.planos.length === 0) {
		const faltantes = resultado.faltantes.length
			? resultado.faltantes.map(({ nome }) => nome)
			: [...new Set(resultado.porFilial.flatMap(({ faltantes }) => faltantes))];
		return (
			<div className={estilos.estadoPrevia}>
				<strong>Não há um plano completo para esta cesta.</strong>
				{faltantes.length > 0 && (
					<p>Sem preço compatível: {faltantes.join(", ")}.</p>
				)}
			</div>
		);
	}

	return (
		<div className={estilos.estadoPrevia}>
			{pendente ? (
				<div className={estilos.destaquePrevia} data-pendente="true">
					<h4>Quanto custa ir até a segunda loja?</h4>
					<p>
						{economiaBruta !== null && economiaBruta > 0 ? (
							<>
								Dividir economiza <strong>{reais(economiaBruta)}</strong> nos
								produtos. Nesse valor de deslocamento, os dois planos empatam.
								Acima dele, uma loja sai mais barata.
							</>
						) : (
							"Só há plano completo em duas lojas. Informe o deslocamento para saber o total."
						)}
					</p>
				</div>
			) : (
				<div className={estilos.destaquePrevia}>
					<h4>
						{empate
							? "Os dois planos empatam"
							: menor.lojas === 1
								? "Comprar tudo em uma loja"
								: "Dividir em duas lojas"}
					</h4>
					{total !== null && (
						<strong className={estilos.totalPrevia}>{reais(total)}</strong>
					)}
					<p>
						{[...new Set(menor.linhas.map(({ filial }) => filial))].join(" + ")}
					</p>
					{total !== null &&
						resultado.orcamento !== null &&
						total > resultado.orcamento && (
							<p>Acima do orçamento em {reais(total - resultado.orcamento)}.</p>
						)}
				</div>
			)}
			<div className={estilos.planosPrevia}>
				{uma && (
					<div>
						<span>Em uma loja</span>
						<strong>{reais(uma.produtos)}</strong>
						<small>Sem segunda parada</small>
					</div>
				)}
				{duas && (
					<div>
						<span>Em duas lojas</span>
						<strong>{reais(duas.total ?? duas.produtos)}</strong>
						<small>
							{duas.deslocamento === null
								? "Produtos; deslocamento a informar"
								: `Produtos ${reais(duas.produtos)} + deslocamento ${reais(duas.deslocamento)}`}
						</small>
					</div>
				)}
			</div>
		</div>
	);
}

export function PreviaCesta({
	cesta,
	problema,
	definirDeslocamento,
}: {
	cesta: Cesta;
	problema: string | undefined;
	definirDeslocamento: (valor: string) => void;
}) {
	const vazia = cesta.itens.length === 0;
	const [consulta, setConsulta] = useState<{
		cesta: Cesta;
		resultado: Resultado | null;
		rodada: number;
		mensagem?: string;
	}>();
	const [rodada, setRodada] = useState(0);

	useEffect(() => {
		if (problema || vazia || !cesta.cidade) return;
		const abortar = new AbortController();
		consultar(cesta, undefined, abortar.signal, false)
			.then((turno) => {
				const resultado = turno.resultado
					? receberResultado(turno.resultado, cesta)
					: null;
				if (!abortar.signal.aborted)
					setConsulta({
						cesta,
						resultado,
						rodada,
						mensagem: resultado ? undefined : turno.resposta,
					});
			})
			.catch((erro: unknown) => {
				if (abortar.signal.aborted) return;
				console.error("Falha na prévia da cesta.", {
					cidade: cesta.cidade,
					erro,
				});
				setConsulta({ cesta, resultado: null, rodada });
			});
		return () => abortar.abort();
	}, [cesta, problema, rodada, vazia]);

	const atual =
		consulta?.cesta === cesta && consulta.rodada === rodada
			? consulta
			: undefined;
	return (
		<section
			className={estilos.previaCesta}
			aria-labelledby="titulo-previa-cesta"
		>
			<h3 id="titulo-previa-cesta">
				{cesta.cidade ? `Prévia em ${cesta.cidade}` : "Prévia da cesta"}
			</h3>
			<div className={estilos.estadoConsulta} aria-live="polite">
				{vazia && <p>Adicione itens para comparar onde comprar.</p>}
				{!vazia && !cesta.cidade && (
					<p>Escolha Itabuna ou Ilhéus no cabeçalho para comparar.</p>
				)}
				{!vazia && cesta.cidade && problema && <p>{problema}</p>}
				{!vazia &&
					cesta.cidade &&
					!problema &&
					(atual?.resultado ? (
						<ResumoPrevia resultado={atual.resultado} />
					) : atual?.mensagem ? (
						<p>{atual.mensagem}</p>
					) : atual ? (
						<>
							<p>Não foi possível atualizar a prévia.</p>
							<button
								className={estilos.textoBotao}
								type="button"
								onClick={() => {
									setRodada((n) => n + 1);
								}}
							>
								Tentar novamente
							</button>
						</>
					) : (
						<p>Calculando a prévia…</p>
					))}
			</div>
			{!vazia && cesta.limite === 2 && (
				<AjusteDeslocamento
					valor={cesta.deslocamento}
					definir={definirDeslocamento}
				/>
			)}
			{atual?.resultado && (
				<p className={estilos.notaPrevia}>
					{atual.resultado.tipo === "simulado"
						? "Preços fictícios."
						: "Preços observados."}{" "}
					Sem garantia de oferta ou estoque.
				</p>
			)}
		</section>
	);
}
