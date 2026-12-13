from rest_framework import viewsets, status, permissions, generics
from rest_framework.decorators import action
from rest_framework.response import Response
from django.db.models import Q
from django.contrib.auth import get_user_model
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework_simplejwt.tokens import RefreshToken
from drf_spectacular.utils import extend_schema, OpenApiParameter, OpenApiTypes
from rest_framework import serializers
from .models import *
from .serializers import *
from .permission import IsOwnerOrSharedAccess
from rest_framework_simplejwt.views import TokenObtainPairView
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView







class EmailTokenObtainPairView(TokenObtainPairView):
    serializer_class = EmailTokenObtainPairSerializer
User = get_user_model()


# --- Serializers temporaires pour la doc si non définis dans serializers.py ---
class PartageRequestSerializer(serializers.Serializer):
    utilisateur_id = serializers.IntegerField(help_text="ID de l'utilisateur avec qui partager")
    niveau_acces = serializers.ChoiceField(choices=['lecture', 'ecriture'], default='lecture', help_text="Niveau d'accès accordé")

class RevokerPartageRequestSerializer(serializers.Serializer):
    utilisateur_id = serializers.IntegerField(help_text="ID de l'utilisateur dont on révoque l'accès")

class LogoutRequestSerializer(serializers.Serializer):
    refresh = serializers.CharField(help_text="Jeton de rafraîchissement (refresh token) JWT")
# ------------------------------------------------------------------------------


# class RegisterView(generics.CreateAPIView):
#     queryset = User.objects.all()
#     permission_classes = [permissions.AllowAny]  
#     serializer_class = RegisterSerializer


User = get_user_model()

class UserViewSet(viewsets.ModelViewSet):
    
    queryset = User.objects.all().order_by('id')

    def get_serializer_class(self):
        # Utiliser RegisterSerializer uniquement pour la création (inscription)
        if self.action == 'create':
            return RegisterSerializer
        # Utiliser un sérialiseur standard pour la lecture, modification, etc.
        return UserCurrentSerializer

    def get_permissions(self):
        
        if self.action == 'create':
            permission_classes = [permissions.AllowAny]
        else:
            permission_classes = [permissions.IsAuthenticated]
        return [permission() for permission in permission_classes]

class EmailTokenObtainPairView(TokenObtainPairView):
    serializer_class = EmailTokenObtainPairSerializer


class LogoutJWTView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        request=LogoutRequestSerializer,
        responses={205: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
        description="Invalide le jeton de rafraîchissement (refresh token) pour déconnecter l'utilisateur."
    )
    def post(self, request):
        try:
            refresh_token = request.data.get("refresh")
            if not refresh_token:
                return Response({"error": "Le jeton refresh est requis."}, status=status.HTTP_400_BAD_REQUEST)

            token = RefreshToken(refresh_token)
            token.blacklist()  

            return Response({"message": "Déconnexion réussie."}, status=status.HTTP_205_RESET_CONTENT)
        except Exception as e:
            return Response({"error": "Jeton invalide ou expiré."}, status=status.HTTP_400_BAD_REQUEST)


class CurrentUserView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        responses={200: UserCurrentSerializer},
        description="Récupère les informations de l'utilisateur actuellement connecté."
    )
    def get(self, request):
        serializer = UserCurrentSerializer(request.user)
        return Response(serializer.data)


class UserListView(generics.ListAPIView):
    queryset = User.objects.all().order_by('id')
    serializer_class = UserCurrentSerializer
    permission_classes = [permissions.IsAuthenticated]


# ==========================================
# 1. CLIENTS VIEWS
# ==========================================
class ClientViewSet(viewsets.ModelViewSet):
    """
    API pour gérer les fiches clients du cabinet.
    """
    queryset = Client.objects.all()
    serializer_class = ClientSerializer
    permission_classes = [permissions.IsAuthenticated]


# ==========================================
# 2. DOSSIERS SYSTÈME VIEWS (Stockage)
# ==========================================
class DossierViewSet(viewsets.ModelViewSet):
    serializer_class = DossierSerializer
    permission_classes = [permissions.IsAuthenticated, IsOwnerOrSharedAccess]

    def get_queryset(self):
        user = self.request.user
        return Dossier.objects.filter(
            Q(proprietaire=user) | Q(permissions_partage__utilisateur=user)
        ).distinct()

    def perform_create(self, serializer):
        serializer.save(proprietaire=self.request.user)

    @extend_schema(
        request=PartageRequestSerializer,
        responses={200: OpenApiTypes.OBJECT, 403: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
        description="Partage un dossier système avec un autre utilisateur."
    )
    @action(detail=True, methods=['post'], url_path='partager')
    def partager(self, request, pk=None):
        dossier = self.get_object()

        if dossier.proprietaire != request.user:
            return Response({'error': 'Seul le propriétaire peut partager ce dossier.'}, status=status.HTTP_403_FORBIDDEN)

        user_id = request.data.get('utilisateur_id')
        niveau_acces = request.data.get('niveau_acces', 'lecture')

        if niveau_acces not in ['lecture', 'ecriture']:
            return Response({'error': 'Niveau d\'accès invalide.'}, status=status.HTTP_400_BAD_REQUEST)

        PermissionDossier.objects.update_or_create(
            dossier=dossier,
            utilisateur_id=user_id,
            defaults={'niveau_acces': niveau_acces}
        )

        return Response({
            'status': f'Dossier partagé avec succès en mode {niveau_acces}.'
        }, status=status.HTTP_200_OK)

    @extend_schema(
        request=RevokerPartageRequestSerializer,
        responses={200: OpenApiTypes.OBJECT, 403: OpenApiTypes.OBJECT},
        description="Révoque l'accès d'un utilisateur à ce dossier système."
    )
    @action(detail=True, methods=['post'], url_path='revoker-partage')
    def revoker_partage(self, request, pk=None):
        dossier = self.get_object()

        if dossier.proprietaire != request.user:
            return Response({'error': 'Action non autorisée.'}, status=status.HTTP_403_FORBIDDEN)

        user_id = request.data.get('utilisateur_id')
        PermissionDossier.objects.filter(dossier=dossier, utilisateur_id=user_id).delete()

        return Response({'status': 'Permission révoquée avec succès.'})


# ==========================================
# 3. DOSSIERS JURIDIQUES VIEWS (Métier)
# ==========================================
class DossierJuridiqueViewSet(viewsets.ModelViewSet):
    """
    API pour la gestion des dossiers juridiques du cabinet (affaires, tribunaux, clients).
    """
    serializer_class = DossierJuridiqueSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.is_staff:
            return Dossier_juridique.objects.all()
        # Les avocats/utilisateurs voient leurs dossiers
        return Dossier_juridique.objects.filter(proprietaire=user)

    def perform_create(self, serializer):
        serializer.save(proprietaire=self.request.user)


# ==========================================
# 4. FICHIERS VIEWS
# ==========================================
class FichierViewSet(viewsets.ModelViewSet):
    serializer_class = FichierSerializer
    permission_classes = [permissions.IsAuthenticated, IsOwnerOrSharedAccess]

    @extend_schema(
        parameters=[
            OpenApiParameter(name='dossier', description='Filtrer par ID du dossier système', required=False, type=OpenApiTypes.INT),
            OpenApiParameter(name='dossier_juridique', description='Filtrer par ID du dossier juridique', required=False, type=OpenApiTypes.INT),
        ],
        description="Liste les fichiers avec possibilité de filtrer par ID de dossier (?dossier=ID ou ?dossier_juridique=ID)."
    )
    def list(self, request, *args, **kwargs):
        """Surchargé uniquement pour afficher les paramètres de filtrage dans Swagger"""
        return super().list(request, *args, **kwargs)

    def get_queryset(self):
        user = self.request.user
        queryset = Fichier.objects.filter(
            Q(proprietaire=user) | Q(permissions_partage__utilisateur=user)
        ).distinct()

        # Filtrer par dossier système si spécifié dans l'URL (?dossier=ID)
        dossier_id = self.request.query_params.get('dossier')
        if dossier_id:
            queryset = queryset.filter(dossier_id=dossier_id)

        # Filtrer par dossier juridique si spécifié dans l'URL (?dossier_juridique=ID)
        dossier_juridique_id = self.request.query_params.get('dossier_juridique')
        if dossier_juridique_id:
            queryset = queryset.filter(dossier_juridique_id=dossier_juridique_id)

        return queryset

    def perform_create(self, serializer):
        serializer.save(proprietaire=self.request.user)

    @extend_schema(
        request=PartageRequestSerializer,
        responses={200: OpenApiTypes.OBJECT, 403: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
        description="Partage un fichier avec un autre utilisateur."
    )
    @action(detail=True, methods=['post'], url_path='partager')
    def partager(self, request, pk=None):
        fichier = self.get_object()

        if fichier.proprietaire != request.user:
            return Response({'error': 'Seul le propriétaire peut partager ce fichier.'}, status=status.HTTP_403_FORBIDDEN)

        user_id = request.data.get('utilisateur_id')
        niveau_acces = request.data.get('niveau_acces', 'lecture')

        if niveau_acces not in ['lecture', 'ecriture']:
            return Response({'error': 'Niveau d\'accès invalide.'}, status=status.HTTP_400_BAD_REQUEST)

        perm, created = PermissionFichier.objects.update_or_create(
            fichier=fichier,
            utilisateur_id=user_id,
            defaults={'niveau_acces': niveau_acces}
        )

        return Response({
            'status': f'Fichier partagé avec succès en mode {niveau_acces}.'
        }, status=status.HTTP_200_OK)

    @extend_schema(
        request=RevokerPartageRequestSerializer,
        responses={200: OpenApiTypes.OBJECT, 403: OpenApiTypes.OBJECT},
        description="Révoque l'accès d'un utilisateur à ce fichier."
    )
    @action(detail=True, methods=['post'], url_path='revoker-partage')
    def revoker_partage(self, request, pk=None):
        fichier = self.get_object()

        if fichier.proprietaire != request.user:
            return Response({'error': 'Action non autorisée.'}, status=status.HTTP_403_FORBIDDEN)

        user_id = request.data.get('utilisateur_id')
        PermissionFichier.objects.filter(fichier=fichier, utilisateur_id=user_id).delete()

        return Response({'status': 'Permission révoquée avec succès.'})
    
# ==========================================
# 5. AUDIENCES VIEWS
# ==========================================
class AudienceViewSet(viewsets.ModelViewSet):
    """
    API pour la planification et le suivi des audiences liées aux dossiers juridiques.
    """
    queryset = Audience.objects.all()
    serializer_class = AudienceSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.is_staff:
            return Audience.objects.all()
        # Filtrer par les audiences liées aux dossiers juridiques appartenant à l'utilisateur
        return Audience.objects.filter(dossier_juridique__proprietaire=user).distinct()


# ==========================================
# 6. NOTIFICATIONS VIEWS
# ==========================================
class NotificationViewSet(viewsets.ModelViewSet):
    """
    API pour gérer les notifications de l'utilisateur connecté (rappels d'audiences, etc.).
    """
    serializer_class = NotificationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Notification.objects.filter(destinataire=self.request.user)

    @action(detail=True, methods=['post'], url_path='marquer-comme-lue')
    def marquer_comme_lue(self, request, pk=None):
        """
        Action personnalisée pour marquer une notification spécifique comme lue.
        """
        notification = self.get_object()
        notification.est_lue = True
        notification.save()
        return Response({'status': 'Notification marquée comme lue.'}, status=status.HTTP_200_OK)



from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import generics, serializers, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import LienDepotEphemere
from .serializers import (
    DepotExterneInfoSerializer,
    DepotExterneUploadSerializer,
    LienDepotEphemereCreateSerializer,
    LienDepotEphemereSerializer,
    RegenererLienSerializer,
)


# Serializers légers pour documenter les réponses spécifiques dans Swagger
class DetailMessageSerializer(serializers.Serializer):
    detail = serializers.CharField()


class DepotExterneErreurSerializer(serializers.Serializer):
    est_valide = serializers.BooleanField(required=False)
    detail = serializers.CharField()


class DepotExterneUploadResponseSerializer(serializers.Serializer):
    message = serializers.CharField()
    fichier_id = serializers.UUIDField()
    nom_original = serializers.CharField()
    taille = serializers.IntegerField()
    mime_type = serializers.CharField()


def _get_lien_ou_erreur(token, mettre_a_jour_acces=False):
    lien = get_object_or_404(
        LienDepotEphemere.objects.select_related(
            'dossier', 'dossier_juridique', 'cree_par'
        ),
        token=token,
    )
    if mettre_a_jour_acces:
        lien.dernier_acces_at = timezone.now()
        lien.save(update_fields=['dernier_acces_at'])
    return lien


# ==========================================
# VUES INTERNES (Authentifiées Archi Doc)
# ==========================================

@extend_schema_view(
    get=extend_schema(
        tags=["Liens de dépôt éphémères (Interne)"],
        summary="Lister les liens de dépôt éphémères",
        description=(
            "Retourne la liste des liens de dépôt créés par l'utilisateur connecté "
            "(ou tous les liens si l'utilisateur est administrateur)."
        ),
        responses={
            200: LienDepotEphemereSerializer(many=True),
            401: OpenApiResponse(description="Authentification requise"),
        },
    ),
    post=extend_schema(
        tags=["Liens de dépôt éphémères (Interne)"],
        summary="Générer un lien de dépôt éphémère",
        description=(
            "Crée un nouveau lien temporaire rattaché à un dossier système ou juridique, "
            "avec durée d'expiration, quotas, limite de taille et métadonnées optionnelles."
        ),
        request=LienDepotEphemereCreateSerializer,
        responses={
            201: LienDepotEphemereSerializer,
            400: OpenApiResponse(description="Données invalides"),
            401: OpenApiResponse(description="Authentification requise"),
        },
        examples=[
            OpenApiExample(
                "Exemple création lien partenaire",
                value={
                    "dossier_juridique": 12,
                    "partenaire_nom": "Partenaire X",
                    "partenaire_contact": "partenaire@exemple.org",
                    "duree_heures": 48,
                    "nombre_uploads_max": 15,
                    "taille_max_mo": 100,
                    "metadata": {"lot": "terrain-nord", "source": "mission-01"},
                },
                request_only=True,
            )
        ],
    ),
)


class LienDepotEphemereListCreateView(generics.ListCreateAPIView):
    """
    GET  : Liste les liens de dépôt éphémères créés par l'utilisateur (ou tous pour admin).
    POST : Génère un nouveau lien de dépôt éphémère pour un dossier ou dossier juridique.
    """
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        qs = LienDepotEphemere.objects.select_related(
            'dossier', 'dossier_juridique', 'cree_par'
        )
        if getattr(user, 'role', None) == 'admin' or user.is_superuser:
            return qs
        return qs.filter(cree_par=user)

    def get_serializer_class(self):
        if self.request.method == 'POST':
            return LienDepotEphemereCreateSerializer
        return LienDepotEphemereSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        lien = serializer.save()
        sortie = LienDepotEphemereSerializer(lien, context={'request': request})
        return Response(sortie.data, status=status.HTTP_201_CREATED)


class LienDepotEphemereRegenererView(APIView):
    """
    POST : Régénère un nouveau token pour ce lien éphémère, réinitialise le compteur
    et prolonge la date d'expiration (l'ancien token devient immédiatement invalide).
    """
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Liens de dépôt éphémères (Interne)"],
        summary="Régénérer l'URL / le token d'un lien éphémère",
        description=(
            "Invalide immédiatement l'ancien token, génère un nouveau token avec une nouvelle "
            "date d'expiration et remet le compteur d'uploads à zéro."
        ),
        request=RegenererLienSerializer,
        responses={
            200: LienDepotEphemereSerializer,
            401: OpenApiResponse(description="Authentification requise"),
            403: OpenApiResponse(response=DetailMessageSerializer, description="Accès refusé"),
            404: OpenApiResponse(description="Lien introuvable"),
        },
        examples=[
            OpenApiExample(
                "Régénérer pour 24h",
                value={"duree_heures": 24},
                request_only=True,
            )
        ],
    )
    def post(self, request, pk):
        lien = get_object_or_404(LienDepotEphemere, pk=pk)

        if (
            lien.cree_par != request.user
            and getattr(request.user, 'role', None) != 'admin'
            and not request.user.is_superuser
        ):
            return Response(
                {"detail": "Vous n'êtes pas autorisé à régénérer ce lien."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = RegenererLienSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        duree_heures = serializer.validated_data.get('duree_heures', 24)

        lien.regenerer(duree_heures=duree_heures, utilisateur=request.user)
        sortie = LienDepotEphemereSerializer(lien, context={'request': request})
        return Response(sortie.data, status=status.HTTP_200_OK)


class LienDepotEphemereRevoquerView(APIView):
    """
    POST : Révoque immédiatement un lien éphémère avant son expiration.
    """
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Liens de dépôt éphémères (Interne)"],
        summary="Révoquer un lien de dépôt éphémère",
        description="Désactive immédiatement le lien afin qu'aucun nouveau dépôt ne puisse être effectué.",
        request=None,
        responses={
            200: DetailMessageSerializer,
            401: OpenApiResponse(description="Authentification requise"),
            403: OpenApiResponse(response=DetailMessageSerializer, description="Accès refusé"),
            404: OpenApiResponse(description="Lien introuvable"),
        },
    )
    def post(self, request, pk):
        lien = get_object_or_404(LienDepotEphemere, pk=pk)

        if (
            lien.cree_par != request.user
            and getattr(request.user, 'role', None) != 'admin'
            and not request.user.is_superuser
        ):
            return Response(
                {"detail": "Vous n'êtes pas autorisé à révoquer ce lien."},
                status=status.HTTP_403_FORBIDDEN,
            )

        lien.est_revoque = True
        lien.save(update_fields=['est_revoque', 'updated_at'])
        return Response(
            {"detail": "Lien de dépôt révoqué avec succès."},
            status=status.HTTP_200_OK,
        )


# ==========================================
# VUES PUBLIQUES (Partenaire externe via token)
# ==========================================

class DepotExterneInfoView(APIView):
    """
    GET : Permet à la page partenaire de vérifier si le lien est valide,
    sa date d'expiration et les limites de dépôt.
    """
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Dépôt externe (Partenaire)"],
        summary="Vérifier la validité et les infos d'un lien de dépôt",
        description=(
            "Endpoint public utilisé par le portail partenaire pour contrôler si le token "
            "est toujours valide, connaître la date d'expiration, la taille max et le quota restant."
        ),
        parameters=[
            OpenApiParameter(
                name="token",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.PATH,
                description="Jeton secret éphémère présent dans l'URL du partenaire",
            )
        ],
        responses={
            200: DepotExterneInfoSerializer,
            404: OpenApiResponse(description="Token inconnu"),
            410: OpenApiResponse(
                response=DepotExterneErreurSerializer,
                description="Lien expiré, régénéré, révoqué ou quota atteint",
            ),
        },
    )
    
    def get(self, request, token):
        lien = _get_lien_ou_erreur(token, mettre_a_jour_acces=True)
        if not lien.est_valide:
            return Response(
                {
                    "est_valide": False,
                    "detail": "Ce lien de dépôt a expiré, a été régénéré ou a atteint sa limite d'envoi.",
                },
                status=status.HTTP_410_GONE,
            )
        serializer = DepotExterneInfoSerializer(lien)
        return Response(serializer.data, status=status.HTTP_200_OK)


class DepotExterneUploadView(APIView):
    """
    POST : Dépose un fichier (document, photo ou vidéo) via le lien éphémère.
    """
    permission_classes = [AllowAny]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        tags=["Dépôt externe (Partenaire)"],
        summary="Téléverser un fichier via un lien éphémère",
        description=(
            "Permet au partenaire externe d'envoyer un document, une photo ou une vidéo "
            "dans le dossier cible associé au token valide."
        ),
        parameters=[
            OpenApiParameter(
                name="token",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.PATH,
                description="Jeton secret éphémère du lien de dépôt",
            )
        ],
        request=DepotExterneUploadSerializer,
        responses={
            201: DepotExterneUploadResponseSerializer,
            400: OpenApiResponse(description="Fichier invalide (taille, extension ou MIME)"),
            404: OpenApiResponse(description="Token inconnu"),
            410: OpenApiResponse(
                response=DepotExterneErreurSerializer,
                description="Lien expiré, régénéré, révoqué ou quota atteint",
            ),
        },
    )
    def post(self, request, token):
        lien = _get_lien_ou_erreur(token, mettre_a_jour_acces=False)

        if not lien.est_valide:
            return Response(
                {
                    "detail": "Ce lien de dépôt n'est plus actif (expiré, régénéré ou quota atteint)."
                },
                status=status.HTTP_410_GONE,
            )

        serializer = DepotExterneUploadSerializer(
            data=request.data, context={'lien': lien, 'request': request}
        )
        serializer.is_valid(raise_exception=True)
        fichier_obj = serializer.save()

        return Response(
            {
                "message": "Fichier déposé avec succès.",
                "fichier_id": str(fichier_obj.id),
                "nom_original": fichier_obj.nom_original,
                "taille": fichier_obj.taille,
                "mime_type": fichier_obj.mime_type,
            },
            status=status.HTTP_201_CREATED,
        )


@extend_schema_view(
    list=extend_schema(
        tags=["Crime faits"],
        summary="Lister les faits crime et pénal",
        parameters=[
            OpenApiParameter(
                name="type_sujet",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                description="Filtrer par type de sujet (humain ou animal).",
                enum=["humain", "animal"],
            ),
            OpenApiParameter(
                name="nature_crime",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                description="Filtrer par nature du crime.",
                enum=["assassinat", "menace", "vol", "agression"],
            ),
            OpenApiParameter(
                name="lieu",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                description="Recherche partielle sur le lieu.",
            ),
        ],
    ),
    retrieve=extend_schema(
        tags=["Faits crime et pénal"],
        summary="Récupérer un fait crime et pénal",
    ),
    create=extend_schema(
        tags=["Faits crime et pénal"],
        summary="Créer un fait crime et pénal",
    ),
    update=extend_schema(
        tags=["Faits crime et pénal"],
        summary="Mettre à jour un fait crime et pénal",
    ),
    partial_update=extend_schema(
        tags=["Faits crime et pénal"],
        summary="Modifier partiellement un fait crime et pénal",
    ),
    destroy=extend_schema(
        tags=["Faits crime et pénal"],
        summary="Supprimer un fait crime et pénal",
    ),
)
class FaitCrimePenalViewSet(viewsets.ModelViewSet):
    serializer_class = FaitCrimePenalSerializer

    def get_queryset(self):
        queryset = FaitCrimePenal.objects.all()

        type_sujet = self.request.query_params.get('type_sujet')
        nature_crime = self.request.query_params.get('nature_crime')
        lieu = self.request.query_params.get('lieu')

        if type_sujet:
            queryset = queryset.filter(type_sujet=type_sujet)
        if nature_crime:
            queryset = queryset.filter(nature_crime=nature_crime)
        if lieu:
            queryset = queryset.filter(lieu__icontains=lieu)

        return queryset