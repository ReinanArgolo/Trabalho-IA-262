BEGIN;

-- Esquema interno, acessado apenas por papéis autorizados no PostgreSQL.
CREATE SCHEMA segunda_parada;
REVOKE ALL ON SCHEMA segunda_parada FROM PUBLIC;

CREATE TABLE segunda_parada.municipio (
    codigo_ibge text PRIMARY KEY CHECK (codigo_ibge ~ '^[0-9]{7}$'),
    nome text NOT NULL CHECK (btrim(nome) <> ''),
    uf text NOT NULL CHECK (uf ~ '^[A-Z]{2}$'),
    UNIQUE (nome, uf)
);

INSERT INTO segunda_parada.municipio (codigo_ibge, nome, uf)
VALUES ('2913606', 'Ilhéus', 'BA'), ('2914802', 'Itabuna', 'BA');

CREATE TABLE segunda_parada.filial (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    municipio_ibge text NOT NULL REFERENCES segunda_parada.municipio (codigo_ibge),
    nome text NOT NULL CHECK (btrim(nome) <> ''),
    endereco text NOT NULL CHECK (btrim(endereco) <> ''),
    UNIQUE (municipio_ibge, nome, endereco),
    UNIQUE (municipio_ibge, id)
);

CREATE TABLE segunda_parada.produto_embalagem (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    categoria text NOT NULL CHECK (btrim(categoria) <> ''),
    marca text NOT NULL CHECK (btrim(marca) <> ''),
    variante text NOT NULL CHECK (btrim(variante) <> ''),
    quantidade numeric NOT NULL CHECK (quantidade > 0 AND quantidade < 'Infinity'::numeric),
    unidade text NOT NULL CHECK (unidade IN ('g', 'kg', 'ml', 'l', 'un')),
    gtin text UNIQUE CHECK (gtin ~ '^([0-9]{8}|[0-9]{12,14})$' AND gtin !~ '^0+$')
);

CREATE TABLE segunda_parada.lote_coleta (
    id text PRIMARY KEY CHECK (btrim(id) <> ''),
    fonte text NOT NULL CHECK (btrim(fonte) <> ''),
    tipo_dado text NOT NULL CHECK (tipo_dado IN ('real', 'simulado')),
    versao_coletor text,
    configuracao jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(configuracao) = 'object'),
    sha256_csv text NOT NULL CHECK (sha256_csv ~ '^[a-f0-9]{64}$'),
    sha256_relatorio text NOT NULL CHECK (sha256_relatorio ~ '^[a-f0-9]{64}$'),
    relatorio_original jsonb NOT NULL CHECK (jsonb_typeof(relatorio_original) = 'object'),
    importado_em timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE segunda_parada.consulta_coleta (
    lote_id text REFERENCES segunda_parada.lote_coleta (id),
    municipio_ibge text REFERENCES segunda_parada.municipio (codigo_ibge),
    termo text CHECK (btrim(termo) <> ''),
    status text NOT NULL CHECK (
        status IN ('ok', 'sem_resultados', 'sem_observacoes_validas', 'erro')
    ),
    coletado_em timestamptz,
    PRIMARY KEY (lote_id, municipio_ibge, termo)
);

CREATE TABLE segunda_parada.observacao_preco (
    lote_id text,
    registro_csv integer CHECK (registro_csv > 0),
    municipio_ibge text NOT NULL,
    termo text NOT NULL,
    filial_id bigint NOT NULL,
    produto_embalagem_id bigint REFERENCES segunda_parada.produto_embalagem (id),
    descricao_original text NOT NULL CHECK (btrim(descricao_original) <> ''),
    gtin_informado text CHECK (
        gtin_informado ~ '^([0-9]{8}|[0-9]{12,14})$' AND gtin_informado !~ '^0+$'
    ),
    quantidade_extraida numeric CHECK (
        quantidade_extraida > 0 AND quantidade_extraida < 'Infinity'::numeric
    ),
    unidade_extraida text CHECK (unidade_extraida IN ('g', 'kg', 'ml', 'l', 'un')),
    preco_centavos integer NOT NULL CHECK (preco_centavos > 0),
    referencia_venda_exibida text NOT NULL CHECK (btrim(referencia_venda_exibida) <> ''),
    coletado_em timestamptz NOT NULL,
    PRIMARY KEY (lote_id, registro_csv),
    FOREIGN KEY (lote_id, municipio_ibge, termo)
        REFERENCES segunda_parada.consulta_coleta (lote_id, municipio_ibge, termo),
    FOREIGN KEY (municipio_ibge, filial_id)
        REFERENCES segunda_parada.filial (municipio_ibge, id),
    CHECK ((quantidade_extraida IS NULL) = (unidade_extraida IS NULL))
);

-- Consultas futuras usam só observações cujo produto foi identificado.
CREATE INDEX observacao_por_municipio_produto_data
    ON segunda_parada.observacao_preco (municipio_ibge, produto_embalagem_id, coletado_em DESC)
    WHERE produto_embalagem_id IS NOT NULL;

COMMIT;
