-- A descrição fiscal abreviada não confirma a conservação do filé.
-- GTIN e linha Congelados > Frango: https://www.bemol.com.br/file-de-peito-de-frango-seara-bandeja-1kg/p
-- Nome completo: https://www.atacadao.com.br/file-de-peito-de-frango-seara-congelado-39632-12027/p
-- Preços vêm exclusivamente do Preço da Hora Bahia.
BEGIN;

INSERT INTO segunda_parada.produto_embalagem (gtin, categoria, marca, variante, quantidade, unidade)
SELECT '7894904015108', 'peito de frango', 'Seara', 'filé congelado', 1, 'kg'
WHERE EXISTS (
    SELECT 1 FROM segunda_parada.observacao_preco o
    JOIN segunda_parada.lote_coleta l ON l.id = o.lote_id AND l.tipo_dado = 'real'
    WHERE (o.lote_id, o.municipio_ibge, o.gtin_informado, o.quantidade_extraida, o.unidade_extraida)
        = ('20261207T234310Z-7e65b152', '2914802', '7894904015108', 1, 'kg')
)
ON CONFLICT (gtin) DO NOTHING;

UPDATE segunda_parada.observacao_preco o
SET produto_embalagem_id = p.id
FROM segunda_parada.produto_embalagem p, segunda_parada.lote_coleta l
WHERE o.lote_id = l.id AND l.tipo_dado = 'real'
  AND o.lote_id = '20261207T234310Z-7e65b152'
  AND o.municipio_ibge = '2914802' AND o.produto_embalagem_id IS NULL
  AND (o.gtin_informado, o.quantidade_extraida, o.unidade_extraida)
      = (p.gtin, p.quantidade, p.unidade)
  AND (p.gtin, p.categoria, p.marca, p.variante, p.quantidade, p.unidade)
      = ('7894904015108', 'peito de frango', 'Seara', 'filé congelado', 1, 'kg')
  AND o.referencia_venda_exibida !~* '(/|por[[:space:]]+) *kg|porção|porcao'
RETURNING o.lote_id, o.registro_csv, p.gtin;

COMMIT;
