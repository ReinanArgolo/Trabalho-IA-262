BEGIN;

DO $$
DECLARE
    id_filial_itabuna bigint;
    id_filial_ilheus bigint;
BEGIN
    IF (SELECT array_agg(codigo_ibge ORDER BY codigo_ibge) FROM segunda_parada.municipio)
        IS DISTINCT FROM ARRAY['2913606', '2914802'] THEN
        RAISE EXCEPTION 'Municípios do piloto incorretos';
    END IF;

    INSERT INTO segunda_parada.filial (municipio_ibge, nome, endereco)
    VALUES ('2914802', 'Mercado Exemplo', 'Rua Um, Itabuna')
    RETURNING id INTO id_filial_itabuna;

    INSERT INTO segunda_parada.filial (municipio_ibge, nome, endereco)
    VALUES ('2913606', 'Mercado Exemplo', 'Rua Dois, Ilhéus')
    RETURNING id INTO id_filial_ilheus;

    INSERT INTO segunda_parada.lote_coleta
        (id, fonte, tipo_dado, sha256_csv, sha256_relatorio, relatorio_original)
    VALUES ('teste', 'fixture', 'simulado', repeat('a', 64), repeat('b', 64), '{}');

    INSERT INTO segunda_parada.consulta_coleta
        (lote_id, municipio_ibge, termo, status)
    VALUES ('teste', '2914802', 'arroz 1kg', 'ok'),
           ('teste', '2913606', 'arroz 1kg', 'sem_resultados');

    -- Aceita observações sem GTIN ou vínculo com o catálogo.
    INSERT INTO segunda_parada.observacao_preco
        (lote_id, registro_csv, municipio_ibge, termo, filial_id, descricao_original,
         preco_centavos, referencia_venda_exibida, coletado_em)
    VALUES ('teste', 1, '2914802', 'arroz 1kg', id_filial_itabuna, 'Arroz Exemplo 1kg',
            399, 'há 2 horas', '2026-11-27T16:00:00Z');

    BEGIN
        INSERT INTO segunda_parada.observacao_preco
        SELECT * FROM segunda_parada.observacao_preco WHERE lote_id = 'teste' AND registro_csv = 1;
        RAISE EXCEPTION 'A mesma linha do lote foi aceita duas vezes';
    EXCEPTION WHEN unique_violation THEN
        NULL;
    END;

    BEGIN
        UPDATE segunda_parada.observacao_preco
        SET filial_id = id_filial_ilheus
        WHERE lote_id = 'teste';
        RAISE EXCEPTION 'Filial de outro município foi aceita';
    EXCEPTION WHEN foreign_key_violation THEN
        NULL;
    END;

    BEGIN
        UPDATE segunda_parada.observacao_preco SET termo = 'café' WHERE lote_id = 'teste';
        RAISE EXCEPTION 'Observação sem a consulta correspondente foi aceita';
    EXCEPTION WHEN foreign_key_violation THEN
        NULL;
    END;

    BEGIN
        UPDATE segunda_parada.observacao_preco SET preco_centavos = 0 WHERE lote_id = 'teste';
        RAISE EXCEPTION 'Preço zerado foi aceito';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;

    BEGIN
        UPDATE segunda_parada.observacao_preco SET quantidade_extraida = 1 WHERE lote_id = 'teste';
        RAISE EXCEPTION 'Quantidade sem unidade foi aceita';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;
END
$$;

ROLLBACK;
