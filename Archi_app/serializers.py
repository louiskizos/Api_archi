from rest_framework import serializers
from rest_framework.validators import UniqueValidator
from django.contrib.auth import get_user_model
from .models import *
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
import os
import magic
from django.db import transaction
from django.db.models import F
from django.utils import timezone


User = get_user_model()


# ==========================================
# 1. UTILISATEURS & AUTHENTIFICATION
# ==========================================
class RegisterSerializer(serializers.ModelSerializer):
    username = serializers.CharField(
        required=True,
        validators=[UniqueValidator(
            queryset=User.objects.all(),
            message="Un utilisateur avec ce nom d'utilisateur existe déjà."
        )]
    )
    email = serializers.EmailField(
        required=False,
        allow_blank=True,
        validators=[UniqueValidator(
            queryset=User.objects.all(),
            message="Un utilisateur avec cet e-mail existe déjà."
        )]
    )
    password = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'}
    )
    role = serializers.ChoiceField(
        choices=getattr(User, 'ROLE_CHOICES', [
            ('admin', 'Administrateur'),
            ('utilisateur', 'Utilisateur'),
            ('invite', 'Invité'),
            ('comptable', 'Comptable'),
            ('rh', 'Ressources Humaines'),
            ('communication', 'Communication'),
            ('avocat', 'Avocat'),
            ('programme', 'Programme'),
            ('secretaire', 'Secrétaire exécutif'),
        ]),
        default='utilisateur'
    )

    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'password', 'role', 'telephone']

    def create(self, validated_data):
        user = User.objects.create_user(
            username=validated_data['username'],
            email=validated_data.get('email', ''),
            password=validated_data['password'],
            role=validated_data.get('role', 'utilisateur'),
            telephone=validated_data.get('telephone', '')
        )
        return user



class EmailTokenObtainPairSerializer(TokenObtainPairSerializer):
    """
    Personnalise SimpleJWT pour utiliser 'email' au lieu de 'username' comme identifiant.
    """
    username_field = 'email'

    def validate(self, attrs):
        email = attrs.get("email")
        password = attrs.get("password")

        if email and password:
            attrs["username"] = email
            
        return super().validate(attrs)


class UserCurrentSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'first_name', 'last_name', 'role', 'telephone']
        read_only_fields = ['id', 'role']    


class UserShareSerializer(serializers.ModelSerializer):
    """Serializer public pour afficher les utilisateurs lors des partages."""
    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'role']


# ==========================================
# 2. CLIENTS
# ==========================================
class ClientSerializer(serializers.ModelSerializer):
    class Meta:
        model = Client
        fields = '__all__'


# ==========================================
# 3. PERMISSIONS
# ==========================================
class PermissionFichierSerializer(serializers.ModelSerializer):
    utilisateur = UserShareSerializer(read_only=True)

    class Meta:
        model = PermissionFichier
        fields = ['id', 'utilisateur', 'niveau_acces']


class PermissionDossierSerializer(serializers.ModelSerializer):
    utilisateur = UserShareSerializer(read_only=True)

    class Meta:
        model = PermissionDossier
        fields = ['id', 'utilisateur', 'niveau_acces']


# ==========================================
# 4. FICHIERS & DOSSIERS SYSTÈME
# ==========================================
class FichierSerializer(serializers.ModelSerializer):
    proprietaire = serializers.ReadOnlyField(source='proprietaire.username')
    permissions_partage = PermissionFichierSerializer(many=True, read_only=True)
    mon_niveau_acces = serializers.SerializerMethodField()

    class Meta:
        model = Fichier
        fields = [
            'id', 'nom_original', 'fichier', 'taille', 
            'mime_type', 'dossier', 'dossier_juridique', 'proprietaire', 
            'is_public', 'permissions_partage', 'mon_niveau_acces',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'taille', 'mime_type', 'proprietaire', 'nom_original']

    def get_mon_niveau_acces(self, obj):
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return None
        if obj.proprietaire == request.user:
            return 'proprietaire'
        perm = obj.permissions_partage.filter(utilisateur=request.user).first()
        return perm.niveau_acces if perm else None


class DossierSerializer(serializers.ModelSerializer):
    proprietaire = serializers.ReadOnlyField(source='proprietaire.username')
    permissions_partage = PermissionDossierSerializer(many=True, read_only=True)
    sous_dossiers = serializers.PrimaryKeyRelatedField(many=True, read_only=True)
    fichiers = FichierSerializer(many=True, read_only=True)

    class Meta:
        model = Dossier
        fields = [
            'id', 'nom', 'parent', 'proprietaire', 
            'permissions_partage', 'sous_dossiers', 'fichiers', 
            'created_at', 'updated_at'
        ]
        read_only_fields = ['proprietaire', 'created_at', 'updated_at']


# ==========================================
# 5. DOSSIERS JURIDIQUES (Métier LegalTech)
# ==========================================
class DossierJuridiqueSerializer(serializers.ModelSerializer):
    proprietaire = serializers.ReadOnlyField(source='proprietaire.username')
    client_detail = ClientSerializer(source='client', read_only=True)
    fichiers_juridiques = FichierSerializer(many=True, read_only=True)

    class Meta:
        model = Dossier_juridique
        fields = [
            'id', 'nom', 'client', 'client_detail', 'type_affaire', 
            'tribunal', 'statut', 'proprietaire', 'fichiers_juridiques', 
            'created_at', 'updated_at'
        ]
        read_only_fields = ['proprietaire', 'created_at', 'updated_at']


# ==========================================
# 6. AUDIENCES & NOTIFICATIONS
# ==========================================
class AudienceSerializer(serializers.ModelSerializer):
    dossier_juridique_nom = serializers.ReadOnlyField(source='dossier_juridique.nom')

    class Meta:
        model = Audience
        fields = [
            'id', 'dossier_juridique', 'dossier_juridique_nom', 
            'date_audience', 'tribunal', 'observations', 
            'rappel_envoye', 'date_creation'
        ]
        read_only_fields = ['rappel_envoye', 'date_creation']


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ['id', 'destinataire', 'titre', 'message', 'type_notification', 'est_lue', 'date_creation']
        read_only_fields = ['destinataire', 'date_creation']


# ==========================================
# 7. GESTION DES UTILISATEURS ET RÔLES
# ==========================================

# Extensions autorisées : documents, images et vidéos
EXTENSIONS_AUTORISEES = {
    # Documents
    '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.csv', '.txt', '.odt', '.ods',
    # Photos / Images
    '.jpg', '.jpeg', '.png', '.webp', '.gif', '.heic',
    # Vidéos
    '.mp4', '.mov', '.avi', '.mkv', '.webm', '.3gp',
}

# Préfixes / types MIME autorisés
MIME_AUTORISES_EXACTS = {
    'application/pdf',
    'application/msword',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'application/vnd.ms-excel',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'text/csv',
    'text/plain',
    'application/vnd.oasis.opendocument.text',
    'application/vnd.oasis.opendocument.spreadsheet',
}


class LienDepotEphemereSerializer(serializers.ModelSerializer):
    url_depot = serializers.SerializerMethodField()
    est_valide = serializers.BooleanField(read_only=True)
    cree_par_username = serializers.CharField(source='cree_par.username', read_only=True)

    class Meta:
        model = LienDepotEphemere
        fields = [
            'id',
            'token',
            'url_depot',
            'dossier',
            'dossier_juridique',
            'cree_par',
            'cree_par_username',
            'partenaire_nom',
            'partenaire_contact',
            'expires_at',
            'est_revoque',
            'est_valide',
            'nombre_uploads_max',
            'nombre_uploads_effectues',
            'taille_max_mo',
            'created_at',
            'updated_at',
            'dernier_acces_at',
        ]
        read_only_fields = [
            'id',
            'token',
            'cree_par',
            'nombre_uploads_effectues',
            'created_at',
            'updated_at',
            'dernier_acces_at',
        ]

    def get_url_depot(self, obj):
        request = self.context.get('request')
        # Tu peux pointer vers une page frontend dédiée ou l'endpoint API
        chemin = f"/depot/{obj.token}"
        if request:
            return request.build_absolute_uri(chemin)
        return chemin


class LienDepotEphemereCreateSerializer(serializers.ModelSerializer):
    duree_heures = serializers.IntegerField(
        write_only=True, required=False, default=24, min_value=1, max_value=720
    )

    class Meta:
        model = LienDepotEphemere
        fields = [
            'id',
            'dossier',
            'dossier_juridique',
            'partenaire_nom',
            'partenaire_contact',
            'duree_heures',
            'expires_at',
            'nombre_uploads_max',
            'taille_max_mo',
        ]
        extra_kwargs = {
            'expires_at': {'required': False},
        }

    def validate(self, attrs):
        if not attrs.get('dossier') and not attrs.get('dossier_juridique'):
            raise serializers.ValidationError(
                "Vous devez sélectionner un dossier système ou un dossier juridique."
            )
        expires_at = attrs.get('expires_at')
        if expires_at and expires_at <= timezone.now():
            raise serializers.ValidationError(
                {"expires_at": "La date d'expiration doit être dans le futur."}
            )
        return attrs

    def create(self, validated_data):
        duree_heures = validated_data.pop('duree_heures', 24)
        if not validated_data.get('expires_at'):
            validated_data['expires_at'] = timezone.now() + timezone.timedelta(
                hours=duree_heures
            )
        validated_data['cree_par'] = self.context['request'].user
        return LienDepotEphemere.objects.create(**validated_data)


class RegenererLienSerializer(serializers.Serializer):
    duree_heures = serializers.IntegerField(
        required=False, default=24, min_value=1, max_value=720
    )


class DepotExterneInfoSerializer(serializers.ModelSerializer):
    dossier_nom = serializers.CharField(source='dossier.nom', read_only=True, default=None)
    dossier_juridique_nom = serializers.CharField(
        source='dossier_juridique.nom', read_only=True, default=None
    )
    est_valide = serializers.BooleanField(read_only=True)
    uploads_restants = serializers.SerializerMethodField()

    class Meta:
        model = LienDepotEphemere
        fields = [
            'partenaire_nom',
            'dossier_nom',
            'dossier_juridique_nom',
            'expires_at',
            'est_valide',
            'nombre_uploads_max',
            'nombre_uploads_effectues',
            'uploads_restants',
            'taille_max_mo',
        ]

    def get_uploads_restants(self, obj):
        return max(0, obj.nombre_uploads_max - obj.nombre_uploads_effectues)


class DepotExterneUploadSerializer(serializers.Serializer):
    fichier = serializers.FileField(write_only=True)
    commentaire = serializers.CharField(
        max_length=500, required=False, allow_blank=True, write_only=True
    )

    def validate_fichier(self, uploaded_file):
        lien: LienDepotEphemere = self.context['lien']

        # 1. Vérification de la taille selon le lien
        taille_max_octets = lien.taille_max_mo * 1024 * 1024
        if uploaded_file.size > taille_max_octets:
            raise serializers.ValidationError(
                f"Le fichier dépasse la taille maximale autorisée ({lien.taille_max_mo} Mo)."
            )

        # 2. Vérification de l'extension
        ext = os.path.splitext(uploaded_file.name)[1].lower()
        if ext not in EXTENSIONS_AUTORISEES:
            raise serializers.ValidationError(
                f"Type de fichier non autorisé ({ext}). Formats acceptés : documents, photos et vidéos."
            )

        # 3. Vérification du type MIME réel (documents, images/*, video/*)
        entete = uploaded_file.read(2048)
        uploaded_file.seek(0)
        mime = magic.from_buffer(entete, mime=True)

        est_image = mime.startswith('image/')
        est_video = mime.startswith('video/')
        est_doc = mime in MIME_AUTORISES_EXACTS

        if not (est_image or est_video or est_doc):
            raise serializers.ValidationError(
                f"Contenu de fichier non autorisé (MIME détecté : {mime})."
            )

        return uploaded_file

    @transaction.atomic
    def create(self, validated_data):
        lien: LienDepotEphemere = self.context['lien']
        uploaded_file = validated_data['fichier']

        # Déterminer le propriétaire du fichier (priorité au propriétaire du dossier cible)
        proprietaire = (
            (lien.dossier.proprietaire if lien.dossier else None)
            or (lien.dossier_juridique.proprietaire if lien.dossier_juridique else None)
            or lien.cree_par
        )

        fichier_obj = Fichier.objects.create(
            nom_original=uploaded_file.name,
            fichier=uploaded_file,
            dossier=lien.dossier,
            dossier_juridique=lien.dossier_juridique,
            proprietaire=proprietaire,
            is_public=False,
        )

        # Incrémentation atomique du compteur d'uploads
        LienDepotEphemere.objects.filter(pk=lien.pk).update(
            nombre_uploads_effectues=F('nombre_uploads_effectues') + 1,
            dernier_acces_at=timezone.now(),
        )
        lien.refresh_from_db()

        # Notification interne pour l'utilisateur ayant généré le lien
        partenaire_label = lien.partenaire_nom or "un partenaire externe"
        cible_label = (
            lien.dossier_juridique.nom
            if lien.dossier_juridique
            else (lien.dossier.nom if lien.dossier else "Archi Doc")
        )
        Notification.objects.create(
            destinataire=lien.cree_par,
            titre="Nouveau fichier déposé via lien éphémère",
            message=(
                f"{partenaire_label} a déposé '{fichier_obj.nom_original}' "
                f"dans '{cible_label}'."
            ),
            type_notification=Notification.TypeNotification.DOCUMENT_AJOUTE,
        )

        return fichier_obj


from rest_framework import serializers
from .models import FaitCrimePenal


class FaitCrimePenalSerializer(serializers.ModelSerializer):
    class Meta:
        model = FaitCrimePenal
        fields = [
            'id',
            'type_sujet',
            'nom_complet',
            'age',
            'observations',
            'etat_civil',
            'numero_identite',
            'profession',
            'adresse_residence',
            'espece',
            'race',
            'nature_crime',
            'date_circonstance',
            'cree_le',
        ]
        read_only_fields = ['id', 'cree_le']

    def validate(self, attrs):
        instance = getattr(self, 'instance', None)
        type_sujet = attrs.get(
            'type_sujet',
            instance.type_sujet if instance else 'humain',
        )
        espece = attrs.get(
            'espece',
            instance.espece if instance else None,
        )

        if type_sujet == 'animal' and not espece:
            raise serializers.ValidationError({
                'espece': "L'espèce est requise lorsque le sujet est un animal."
            })

        return attrs