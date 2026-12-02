from django.contrib import admin
from django.urls import path
from estoque import api, views

urlpatterns = [

    # ADMIN

    path('admin/', admin.site.urls),

    # AUTENTICAÇÃO

    path('', views.home, name='home'),

    path(
        'registro/',
        views.registro,
        name='registro'
    ),

    path(
        'logout/',
        views.sair,
        name='logout'
    ),

    # MENU

    path(
        'menu/',
        views.menu,
        name='menu'
    ),

    # ESTOQUE

    path(
        'visualizar/',
        views.visualizar,
        name='visualizar'
    ),

    path(
        'editar/',
        views.editar,
        name='editar'
    ),

    path(
        'adicionar/',
        views.adicionar,
        name='adicionar'
    ),

    path(
        'atualizar/<int:id>/',
        views.atualizar,
        name='atualizar'
    ),

    path(
        'deletar/<int:id>/',
        views.deletar,
        name='deletar'
    ),

    path(
        'etiqueta/<int:id>/',
        views.etiqueta,
        name='etiqueta'
    ),

    path(
        'etiqueta/<int:id>/qrcode/',
        views.etiqueta_qrcode,
        name='etiqueta_qrcode'
    ),

    # RELATÓRIOS

    path(
        'relatorios/',
        views.relatorios,
        name='relatorios'
    ),

    # PERFIL

    path(
        'perfil/',
        views.perfil,
        name='perfil'
    ),

    path(
        'excluir-perfil/',
        views.excluir_perfil,
        name='excluir_perfil'
    ),

    # PWA

    path(
        'manifest.json',
        views.pwa_manifest,
        name='pwa_manifest'
    ),

    path(
        'sw.js',
        views.pwa_service_worker,
        name='pwa_sw'
    ),

    path(
        'offline/',
        views.offline,
        name='offline'
    ),

    # API REST & IMPORTAÇÃO EM LOTE

    path(
        'api/health/',
        api.api_health,
        name='api_health'
    ),

    path(
        'api/docs/',
        api.api_docs,
        name='api_docs'
    ),

    path(
        'api/itens/',
        api.api_itens,
        name='api_itens'
    ),

    path(
        'api/itens/lote/',
        api.api_itens_lote,
        name='api_itens_lote'
    ),

    path(
        'api/itens/<str:codigo>/',
        api.api_item_por_codigo,
        name='api_item_por_codigo'
    ),

]