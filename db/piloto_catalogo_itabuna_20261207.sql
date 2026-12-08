-- Revisão manual da cesta de Itabuna: descrições e GTINs dos lotes abaixo.
-- Exclui instantâneos da revisão de massas secas, temperos do feijão,
-- lanches da salsicha e códigos com pesos contraditórios.
-- Nova execução não duplica produtos nem substitui vínculos já revisados.
BEGIN;

CREATE TEMP TABLE itens_revisados_itabuna (
    lote text NOT NULL, termo text NOT NULL, gtin text NOT NULL,
    categoria text NOT NULL, marca text NOT NULL, variante text NOT NULL,
    quantidade numeric NOT NULL, unidade text NOT NULL
) ON COMMIT DROP;

INSERT INTO itens_revisados_itabuna VALUES
    ('20261207T203615Z-88e8e9b1', 'pão de forma', '7891962051338', 'pão', 'Visconti', 'de forma tradicional', 400, 'g'),
    ('20261207T203615Z-88e8e9b1', 'pão de forma', '7891962064048', 'pão', 'Bauducco', 'de forma tradicional', 390, 'g'),
    ('20261207T203615Z-88e8e9b1', 'pão de forma', '7898253589471', 'pão', 'Limiar', 'de forma tradicional', 400, 'g'),
    ('20261207T203615Z-88e8e9b1', 'pão de forma', '7898273230063', 'pão', 'Divino', 'de forma tradicional', 400, 'g'),
    ('20261207T203615Z-88e8e9b1', 'feijão', '7898902334186', 'feijão', 'Pop Lar', 'carioca', 1, 'kg'),
    ('20261207T203615Z-88e8e9b1', 'feijão', '7897051900655', 'feijão', 'Dular', 'preto', 500, 'g'),
    ('20261207T203615Z-88e8e9b1', 'feijão', '7898902334032', 'feijão', 'Padim', 'fradinho tipo 1', 500, 'g'),
    ('20261207T203615Z-88e8e9b1', 'salsicha', '7896481911842', 'salsicha', 'Frisa', 'Viena em lata', 180, 'g'),
    ('20261207T203615Z-88e8e9b1', 'salsicha', '7899567218231', 'salsicha', 'Bordon', 'aperitivo', 250, 'g'),
    ('20261207T203810Z-f3dfa1f8', 'macarrão 500g', '7896005213018', 'macarrão', 'Brandini', 'espaguete', 500, 'g'),
    ('20261207T203810Z-f3dfa1f8', 'macarrão 500g', '7896005276464', 'macarrão', 'Brandini', 'parafuso', 500, 'g'),
    ('20261207T203810Z-f3dfa1f8', 'macarrão 500g', '7896022200756', 'macarrão', 'Galo', 'espaguete', 500, 'g'),
    ('20261207T203810Z-f3dfa1f8', 'macarrão 500g', '7896022200572', 'macarrão', 'Galo', 'pena de sêmola', 500, 'g'),
    ('20261207T203810Z-f3dfa1f8', 'macarrão 500g', '7896212920419', 'macarrão', 'Safra', 'parafuso de sêmola', 500, 'g'),
    ('20261207T203810Z-f3dfa1f8', 'macarrão 500g', '7897051902826', 'macarrão', 'Dular', 'comum', 500, 'g'),
    ('20261207T203810Z-f3dfa1f8', 'molho de tomate', '7896036098981', 'molho de tomate', 'Pomodoro', 'não informada', 300, 'g'),
    ('20261207T203810Z-f3dfa1f8', 'molho de tomate', '7898045702309', 'molho de tomate', 'Val', 'não informada', 240, 'g'),
    ('20261207T203810Z-f3dfa1f8', 'molho de tomate', '7898556015240', 'molho de tomate', 'Califrut', 'refogado', 300, 'g'),
    ('20261207T203810Z-f3dfa1f8', 'molho de tomate', '7908235000259', 'molho de tomate', 'Julieta', 'tradicional', 310, 'g'),
    ('20261207T203810Z-f3dfa1f8', 'Elefante', '7896036000793', 'extrato de tomate', 'Elefante', 'tradicional', 135, 'g'),
    ('20261207T203810Z-f3dfa1f8', 'Elefante', '7896036001349', 'extrato de tomate', 'Elefante', 'sachê', 190, 'g'),
    ('20261207T203810Z-f3dfa1f8', 'Elefante', '7896036095041', 'extrato de tomate', 'Elefante', 'lata', 130, 'g'),
    ('20261207T203938Z-c1862821', 'acucar', '7898920795259', 'açúcar', 'Baiano', 'cristal', 1, 'kg'),
    ('20261207T203938Z-c1862821', 'acucar', '7898935435669', 'açúcar', 'Bella In Natura', 'cristal', 700, 'g'),
    ('20261207T215933Z-c877f97f', 'biscoito de maisena', '7891000365335', 'biscoito de maisena', 'Passatempo', 'maisena', 170, 'g'),
    ('20261207T215933Z-c877f97f', 'biscoito de maisena', '7896214401701', 'biscoito de maisena', 'Juvis', 'maisena', 300, 'g'),
    ('20261207T215933Z-c877f97f', 'leite sem lactose', '7896051169635', 'leite', 'BH', 'sem lactose', 1, 'l'),
    ('20261207T215933Z-c877f97f', 'leite sem lactose', '7898215152811', 'leite', 'Piracanjuba', 'sem lactose', 1, 'l'),
    ('20261207T215933Z-c877f97f', 'leite sem lactose', '7898215157458', 'leite', 'Molico', 'sem lactose', 1, 'l'),
    ('20261207T215933Z-c877f97f', 'leite sem lactose', '7898215157830', 'leite', 'Piracanjuba', 'sem lactose', 1, 'l'),
    ('20261207T215933Z-c877f97f', 'leite sem lactose', '7898387120533', 'leite', 'Natville', 'sem lactose', 1, 'l'),
    ('20261207T215933Z-c877f97f', 'leite sem lactose', '7898403782011', 'leite', 'Betânia', 'sem lactose', 1, 'l');

INSERT INTO segunda_parada.produto_embalagem (gtin, categoria, marca, variante, quantidade, unidade)
SELECT DISTINCT r.gtin, r.categoria, r.marca, r.variante, r.quantidade, r.unidade
FROM itens_revisados_itabuna r
WHERE EXISTS (
    SELECT 1 FROM segunda_parada.observacao_preco o
    JOIN segunda_parada.lote_coleta l ON l.id = o.lote_id AND l.tipo_dado = 'real'
    WHERE o.municipio_ibge = '2914802' AND (o.lote_id, o.termo, o.gtin_informado,
          o.quantidade_extraida, o.unidade_extraida) =
          (r.lote, r.termo, r.gtin, r.quantidade, r.unidade)
)
ON CONFLICT (gtin) DO NOTHING;

WITH vinculadas AS (
    UPDATE segunda_parada.observacao_preco o
    SET produto_embalagem_id = p.id
    FROM itens_revisados_itabuna r
    JOIN segunda_parada.produto_embalagem p ON p.gtin = r.gtin
    JOIN segunda_parada.lote_coleta l ON l.id = r.lote AND l.tipo_dado = 'real'
    WHERE o.municipio_ibge = '2914802' AND o.produto_embalagem_id IS NULL
      AND (o.lote_id, o.termo, o.gtin_informado, o.quantidade_extraida, o.unidade_extraida) =
          (r.lote, r.termo, r.gtin, r.quantidade, r.unidade)
      AND (p.categoria, p.marca, p.variante, p.quantidade, p.unidade) =
          (r.categoria, r.marca, r.variante, r.quantidade, r.unidade)
    RETURNING p.categoria
)
SELECT categoria, count(*) AS novos_vinculos FROM vinculadas GROUP BY categoria ORDER BY categoria;

COMMIT;
