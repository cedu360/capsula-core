"""Camada social do Capsula: posts, curtidas e comentários."""

from capsula.social.posts import (  # noqa: F401
    Post,
    carregar_feed,
    evento_apagar,
    evento_comentar,
    evento_curtir,
    evento_publicar,
    extrair_hashtags,
    get_post,
    listar,
)
