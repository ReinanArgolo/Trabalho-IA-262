-- Revisão conservadora de arroz e café no lote real 20261127T173739Z-849cfac1.
-- GTIN, marca, variante e embalagem conferidos nas descrições do lote.
-- Exclui balas, substitutos de café, registros sem GTIN e produtos ambíguos.
-- Reexecução não altera vínculos existentes nem cria produtos duplicados.
BEGIN;

CREATE TEMP TABLE itens_revisados_piloto (
    gtin text PRIMARY KEY,
    categoria text NOT NULL,
    marca text NOT NULL,
    variante text NOT NULL,
    quantidade numeric NOT NULL,
    unidade text NOT NULL,
    termo text NOT NULL
) ON COMMIT DROP;

INSERT INTO itens_revisados_piloto VALUES
    ('7897626300125', 'arroz', 'Vó Olímpio', 'parboilizado tipo 1', 1, 'kg', 'arroz 1kg'),
    ('7897626300149', 'arroz', 'Vó Olímpio', 'branco tipo 1', 1, 'kg', 'arroz 1kg'),
    ('7896009866050', 'arroz', 'Sepé', 'parboilizado', 1, 'kg', 'arroz 1kg'),
    ('7899676511018', 'arroz', 'Tia Dora', 'parboilizado tipo 1', 1, 'kg', 'arroz 1kg'),
    ('7896005800010', 'café', 'Três Corações', 'tradicional', 500, 'g', 'café 500g'),
    ('7896005800546', 'café', 'Três Corações', 'forte', 500, 'g', 'café 500g'),
    ('7896045102440', 'café', 'Três Corações', 'tradicional a vácuo', 500, 'g', 'café 500g'),
    ('7896089011357', 'café', 'Pilão', 'tradicional a vácuo', 500, 'g', 'café 500g'),
    ('7891091011463', 'café', 'São Braz', 'família a vácuo', 500, 'g', 'café 500g');

INSERT INTO segunda_parada.produto_embalagem
    (gtin, categoria, marca, variante, quantidade, unidade)
SELECT r.gtin, r.categoria, r.marca, r.variante, r.quantidade, r.unidade
FROM itens_revisados_piloto r
WHERE EXISTS (
    SELECT 1
    FROM segunda_parada.observacao_preco o
    JOIN segunda_parada.lote_coleta l ON l.id = o.lote_id
    WHERE l.id = '20261127T173739Z-849cfac1' AND l.tipo_dado = 'real'
      AND (o.gtin_informado, o.termo, o.quantidade_extraida, o.unidade_extraida) =
          (r.gtin, r.termo, r.quantidade, r.unidade)
)
ON CONFLICT (gtin) DO NOTHING;

WITH vinculadas AS (
    UPDATE segunda_parada.observacao_preco o
    SET produto_embalagem_id = p.id
    FROM itens_revisados_piloto r
    JOIN segunda_parada.produto_embalagem p ON p.gtin = r.gtin
    JOIN segunda_parada.lote_coleta l
      ON l.id = '20261127T173739Z-849cfac1' AND l.tipo_dado = 'real'
    WHERE o.lote_id = l.id AND o.produto_embalagem_id IS NULL
      AND (o.gtin_informado, o.termo, o.quantidade_extraida, o.unidade_extraida) =
          (r.gtin, r.termo, r.quantidade, r.unidade)
      AND (p.categoria, p.marca, p.variante, p.quantidade, p.unidade) =
          (r.categoria, r.marca, r.variante, r.quantidade, r.unidade)
    RETURNING o.municipio_ibge
)
SELECT m.nome AS cidade, count(*) AS novos_vinculos
FROM vinculadas v
JOIN segunda_parada.municipio m ON m.codigo_ibge = v.municipio_ibge
GROUP BY m.nome
ORDER BY m.nome;

COMMIT;
