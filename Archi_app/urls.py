from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import *

router = DefaultRouter()

# Enregistrement de tous les ViewSets (système et juridique)
router.register(r'clients', ClientViewSet, basename='client')
router.register(r'dossiers', DossierViewSet, basename='dossier')
router.register(r'dossiers-juridiques', DossierJuridiqueViewSet, basename='dossier-juridique')
router.register(r'fichiers', FichierViewSet, basename='fichier')
router.register(r'audiences', AudienceViewSet, basename='audience')
router.register(r'notifications', NotificationViewSet, basename='notification')
router.register(r'auth/register', UserViewSet, basename='utilisateur')  # Gestion des utilisateurs
router.register(r'crime', FaitCrimePenalViewSet, basename='crime')



urlpatterns = [
    # Routes automatiques du routeur DRF
    path('', include(router.urls)),

    # Authentification, Profil & Gestion des utilisateurs
    path('auth/me/', CurrentUserView.as_view(), name='current-user'),
    path('auth/logout/', LogoutJWTView.as_view(), name='logout'),
    path('users/', UserListView.as_view(), name='user-list'),
    path('auth/login/', EmailTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('liens-depot/',LienDepotEphemereListCreateView.as_view(),name='lien-depot-liste-creer',),
    path('liens-depot/<uuid:pk>/regenerer/',LienDepotEphemereRegenererView.as_view(),name='lien-depot-regenerer',),
    path('liens-depot/<uuid:pk>/revoquer/',LienDepotEphemereRevoquerView.as_view(),name='lien-depot-revoquer',),
    
        # Accès partenaire externe via token éphémère
    path('depot/<str:token>/infos/',DepotExterneInfoView.as_view(),name='depot-externe-infos',),
    path('depot_fichier/<str:token>/upload/',DepotExterneUploadView.as_view(),name='depot-externe-upload',),
]


