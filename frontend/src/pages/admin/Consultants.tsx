import React, { useState, useEffect, useCallback } from "react";
import { useTranslation } from "react-i18next";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import AdminLayout from "@/components/admin/AdminLayout";
import {
  PlusIcon, SearchIcon, Edit2Icon, Trash2Icon, RefreshCwIcon, UserCogIcon,
  FileTextIcon, ListIcon, CalendarIcon, MapPinIcon, PhoneIcon, MailIcon, 
  BriefcaseIcon, ImageIcon, StarIcon, AwardIcon, TrendingUpIcon, UsersIcon,
  XIcon, GraduationCapIcon, Users2Icon
} from "lucide-react";
import { toast } from "sonner";
import axios from "axios";
import { Link } from "react-router-dom";

interface Consultant {
  id: number;
  user?: number;
  nom: string;
  prenom: string;
  email: string;
  telephone: string;
  pays: string;
  ville?: string;
  date_debut_dispo: string;
  date_fin_dispo: string;
  cv?: string;
  photo?: string;
  expertise: string;
  domaine_principal: string;
  specialite: string;
  statut?: string;
  is_validated: boolean;
  // Nouveaux champs pour l'expertise
  annees_experience?: number;
  formation_niveau?: string;
  certifications_count?: number;
  projets_realises?: number;
  leadership_experience?: boolean;
  international_experience?: boolean;
  expertise_score?: number;
}

interface Competence {
  id: number;
  nom_competence: string;
  niveau: number;
}

interface Stats {
  total: number;
  active: number;
  expert: number;
  senior: number;
  domains: { [key: string]: number };
}

const API_URL = "http://localhost:8000/api";

// Configuration des domaines et expertises
const DOMAINS = [
  { value: 'DIGITAL', label: 'Digital et Télécoms' },
  { value: 'FINANCE', label: 'Secteur bancaire et financier' },
  { value: 'ENERGIE', label: 'Transition énergétique' },
  { value: 'INDUSTRIE', label: 'Industrie et Mines' }
];

const EXPERTISE_LEVELS = [
  { value: 'Débutant', label: 'Débutant (0-2 ans)' },
  { value: 'Intermédiaire', label: 'Intermédiaire (3-7 ans)' },
  { value: 'Expert', label: 'Expert (8+ ans)' },
  { value: 'Senior', label: 'Senior Expert (15+ ans)' }
];

const FORMATION_LEVELS = [
  { value: 'BAC', label: 'Baccalauréat' },
  { value: 'BAC+2', label: 'BTS/DUT/DEUG' },
  { value: 'BAC+3', label: 'Licence/Bachelor' },
  { value: 'BAC+4', label: 'Maîtrise' },
  { value: 'BAC+5', label: 'Master/Ingénieur' },
  { value: 'BAC+8', label: 'Doctorat/PhD' }
];

// Règles de validation
const validateConsultantForm = (formData: any) => {
  const errors: { [key: string]: string } = {};
  
  if (!formData.nom || formData.nom.trim().length < 2) {
    errors.nom = "Le nom doit contenir au moins 2 caractères";
  }
  
  if (!formData.prenom || formData.prenom.trim().length < 2) {
    errors.prenom = "Le prénom doit contenir au moins 2 caractères";
  }
  
  if (!formData.email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(formData.email)) {
    errors.email = "Veuillez saisir un email valide";
  }
  
  if (!formData.telephone || formData.telephone.trim().length < 8) {
    errors.telephone = "Le numéro de téléphone doit contenir au moins 8 caractères";
  }
  
  if (!formData.pays || formData.pays.trim().length < 2) {
    errors.pays = "Veuillez saisir un pays";
  }
  
  if (!formData.date_debut_dispo || !formData.date_fin_dispo) {
    errors.disponibilite = "Les dates de disponibilité sont requises";
  } else if (new Date(formData.date_debut_dispo) >= new Date(formData.date_fin_dispo)) {
    errors.disponibilite = "La date de fin doit être postérieure à la date de début";
  }
  
  if (!formData.specialite || formData.specialite.trim().length < 5) {
    errors.specialite = "Veuillez préciser votre spécialité (minimum 5 caractères)";
  }
  
  return {
    isValid: Object.keys(errors).length === 0,
    errors
  };
};

const Consultants: React.FC = () => {
  const { t } = useTranslation();
  
  // États principaux
  const [consultants, setConsultants] = useState<Consultant[]>([]);
  const [searchTerm, setSearchTerm] = useState("");
  const [loading, setLoading] = useState(true);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editing, setEditing] = useState<Consultant | null>(null);
  const [formData, setFormData] = useState<any>({});
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);
  const [consultantToDelete, setConsultantToDelete] = useState<Consultant | null>(null);
  const [pendingCount, setPendingCount] = useState(0);
  const [activeFilter, setActiveFilter] = useState("all");
  const [stats, setStats] = useState<Stats>({ total: 0, active: 0, expert: 0, senior: 0, domains: {} });
  const [isDeleting, setIsDeleting] = useState(false);
  const [previewImage, setPreviewImage] = useState<string | null>(null);
  const [validationErrors, setValidationErrors] = useState<{ [key: string]: string }>({});
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Calcul des statistiques
  const calculateStats = useCallback((consultants: Consultant[]) => {
    const total = consultants.length;
    const active = consultants.filter(c => c.statut === "Actif").length;
    const expert = consultants.filter(c => c.expertise === "Expert").length;
    const senior = consultants.filter(c => c.expertise === "Senior").length;
    
    const domains: { [key: string]: number } = {};
    consultants.forEach(c => {
      domains[c.domaine_principal] = (domains[c.domaine_principal] || 0) + 1;
    });

    setStats({ total, active, expert, senior, domains });
  }, []);

  // Récupération des consultants
  const fetchConsultants = useCallback(async () => {
    setLoading(true);
    try {
      const response = await axios.get(`${API_URL}/admin/consultants/`);
      
      let consultantsData: Consultant[] = [];
      if (response.data.success && Array.isArray(response.data.data)) {
        consultantsData = response.data.data;
      } else if (Array.isArray(response.data)) {
        consultantsData = response.data;
      } else {
        console.error("Format de réponse inattendu:", response.data);
        toast.error(t('admin.consultants.invalidData'));
        return;
      }
      
      setConsultants(consultantsData);
      calculateStats(consultantsData);
      
      if (consultantsData.length > 0) {
        toast.success(`${consultantsData.length} ${t('admin.consultants.toast.loaded')}`);
      }
    } catch (error: any) {
      console.error("Erreur lors du chargement des consultants:", error);
      const errorMessage = error.response?.data?.error || t('admin.consultants.loadError');
      toast.error(errorMessage);
      setConsultants([]);
    } finally {
      setLoading(false);
    }
  }, [calculateStats, t]);

  // Récupération du nombre de consultants en attente
  const fetchPendingCount = useCallback(async () => {
    try {
      const response = await axios.get(`${API_URL}/admin/consultants/pending/`);
      
      let count = 0;
      if (response.data.success && Array.isArray(response.data.data)) {
        count = response.data.data.length;
      } else if (Array.isArray(response.data)) {
        count = response.data.length;
      } else if (typeof response.data.count === 'number') {
        count = response.data.count;
      }
      
      setPendingCount(count);
    } catch (error) {
      console.error("Erreur lors du chargement des consultants en attente:", error);
      setPendingCount(0);
    }
  }, []);

  useEffect(() => {
    fetchConsultants();
    fetchPendingCount();
  }, [fetchConsultants, fetchPendingCount]);

  // CORRECTION: Gestion du formulaire améliorée
  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    
    if (isSubmitting) {
      return; // Éviter les soumissions multiples
    }
    
    // Validation côté client
    const validation = validateConsultantForm(formData);
    if (!validation.isValid) {
      setValidationErrors(validation.errors);
      toast.error(t('admin.consultants.dialog.formErrors'));
      return;
    }
    
    // Validation supplémentaire pour la création
    if (!editing && !formData.password) {
      setValidationErrors({ password: t('admin.consultants.dialog.passwordRequired') });
      toast.error(t('admin.consultants.dialog.passwordRequired'));
      return;
    }
    
    setValidationErrors({});
    setIsSubmitting(true);
    const loadingToast = toast.loading(editing ? t('admin.consultants.dialog.updating') : t('admin.consultants.dialog.creating'));
    
    try {
      // Préparer les données
      const payload = new FormData();
      
      // Ajouter tous les champs texte
      Object.entries(formData).forEach(([key, value]) => {
        if (value !== null && value !== undefined && value !== '') {
          // CORRECTION: Gestion spéciale des fichiers
          if (key === 'photo') {
            if (value instanceof File) {
              payload.append(key, value);
            }
            // Ne pas ajouter si c'est juste une URL existante
          } else if (key === 'cv') {
            if (value instanceof File) {
              payload.append(key, value);
            }
            // Ne pas ajouter si c'est juste une URL existante
          } else if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
            payload.append(key, String(value));
          }
        }
      });
      
      let response;
      if (editing) {
        // Modification
        response = await axios.put(`${API_URL}/admin/consultants/${editing.id}/`, payload, {
          headers: { 'Content-Type': 'multipart/form-data' }
        });
      } else {
        // Création
        response = await axios.post(`${API_URL}/consultant/register/`, payload, {
          headers: { 'Content-Type': 'multipart/form-data' }
        });
      }
      
      // Gérer la réponse
      if (response.data.success || response.status === 200) {
        const consultantData = response.data.data || response.data;
        
        if (editing) {
          // CORRECTION: Actualiser la liste après modification
          await fetchConsultants();
          toast.dismiss(loadingToast);
          toast.success(t('admin.consultants.toast.updateSuccess'));
        } else {
          // Ajout à la liste
          setConsultants(prev => [...prev, consultantData]);
          toast.dismiss(loadingToast);
          toast.success(t('admin.consultants.toast.addSuccess'));
        }
        
        // Fermer le dialogue et réinitialiser
        setDialogOpen(false);
        setEditing(null);
        setPreviewImage(null);
        setFormData({});
        setValidationErrors({});
        
        // Recalculer les statistiques
        calculateStats(consultants);
        fetchPendingCount();
      } else {
        toast.dismiss(loadingToast);
        const errorMessage = response.data.error || t('admin.consultants.toast.error');
        toast.error(errorMessage);
      }
      
    } catch (error: any) {
      console.error("Erreur lors de l'enregistrement:", error);
      toast.dismiss(loadingToast);
      
      let errorMessage = t('admin.consultants.toast.error');
      if (error.response?.data?.error) {
        errorMessage = error.response.data.error;
      } else if (error.response?.data?.errors) {
        // Gestion des erreurs de validation multiples
        const errors = Object.entries(error.response.data.errors)
          .map(([field, messages]) => `${field}: ${Array.isArray(messages) ? messages.join(', ') : messages}`)
          .join('; ');
        errorMessage = `${t('admin.consultants.dialog.validationErrors')}: ${errors}`;
        
        // Afficher les erreurs dans le formulaire
        if (typeof error.response.data.errors === 'object') {
          setValidationErrors(error.response.data.errors);
        }
      } else if (error.response?.data?.message) {
        errorMessage = error.response.data.message;
      }
      
      toast.error(errorMessage);
    } finally {
      setIsSubmitting(false);
    }
  };

  // CORRECTION: Ouverture du dialogue améliorée
  const openDialog = (consultant?: Consultant) => {
    setValidationErrors({});
    
    if (consultant) {
      setEditing(consultant);
      setFormData({ ...consultant });
      // CORRECTION: Gérer l'image existante sans la définir comme File
      if (consultant.photo) {
        setPreviewImage(getImageUrl(consultant.photo));
      } else {
        setPreviewImage(null);
      }
    } else {
      setEditing(null);
      setFormData({
        nom: "",
        prenom: "",
        email: "",
        telephone: "",
        pays: "",
        ville: "",
        date_debut_dispo: "",
        date_fin_dispo: "",
        domaine_principal: "DIGITAL",
        specialite: "",
        expertise: "Débutant",
        // Nouveaux champs d'expertise
        annees_experience: 0,
        formation_niveau: "BAC+3",
        certifications_count: 0,
        projets_realises: 0,
        leadership_experience: false,
        international_experience: false,
        cv: null,
        photo: null,
        password: ""
      });
      setPreviewImage(null);
    }
    setDialogOpen(true);
  };

  // Ouverture du dialogue de suppression
  const openDeleteDialog = (consultant: Consultant) => {
    setConsultantToDelete(consultant);
    setDeleteDialogOpen(true);
  };

  // Suppression d'un consultant
  const handleDelete = async () => {
    if (!consultantToDelete || isDeleting) return;

    setIsDeleting(true);
    
    try {
      const consultantId = consultantToDelete.id;
      const consultantName = `${consultantToDelete.prenom} ${consultantToDelete.nom}`;
      
      // Fermer immédiatement le dialogue
      setDeleteDialogOpen(false);
      
      // Mise à jour optimiste de l'UI
      setConsultants(prev => prev.filter(c => c.id !== consultantId));
      
      const loadingToast = toast.loading(t('admin.consultants.delete.deleting'));
      
      const response = await axios.delete(`${API_URL}/admin/consultants/${consultantId}/`);
      
      if (response.data.success) {
        // Recalculer les stats
        const updatedConsultants = consultants.filter(c => c.id !== consultantId);
        calculateStats(updatedConsultants);
        fetchPendingCount();
        
        toast.dismiss(loadingToast);
        toast.success(`${t('admin.consultants.toast.deleteSuccess')} "${consultantName}"`);
      } else {
        // Restaurer en cas d'erreur
        fetchConsultants();
        toast.dismiss(loadingToast);
        toast.error(response.data.error || t('admin.consultants.toast.deleteError'));
      }
    } catch (error: any) {
      console.error("Erreur lors de la suppression:", error);
      
      // Restaurer la liste en cas d'erreur
      fetchConsultants();
      
      let errorMessage = t('admin.consultants.toast.deleteError');
      if (error.response?.data?.error) {
        errorMessage = error.response.data.error;
      }
      
      toast.error(errorMessage);
    } finally {
      setIsDeleting(false);
      setConsultantToDelete(null);
    }
  };

  // Filtrage des consultants
  const filterByStatus = (consultants: Consultant[], status: string) => {
    if (status === "all") return consultants;
    return consultants.filter(c => c.statut === status);
  };

  const filteredConsultants = filterByStatus(
    consultants.filter(
      (c) =>
        c.prenom?.toLowerCase().includes(searchTerm.toLowerCase()) ||
        c.nom?.toLowerCase().includes(searchTerm.toLowerCase()) ||
        c.email?.toLowerCase().includes(searchTerm.toLowerCase()) ||
        (c.specialite && c.specialite.toLowerCase().includes(searchTerm.toLowerCase())) ||
        (c.domaine_principal && c.domaine_principal.toLowerCase().includes(searchTerm.toLowerCase()))
    ),
    activeFilter
  );

  // Utilitaires
  const getDomainName = (code: string) => {
    const domain = DOMAINS.find(d => d.value === code);
    return domain ? domain.label : code;
  };

  const getDomainBadgeColor = (domain: string) => {
    switch (domain) {
      case "DIGITAL": return "bg-blue-100 text-blue-800 border-blue-300";
      case "FINANCE": return "bg-green-100 text-green-800 border-green-300";
      case "ENERGIE": return "bg-yellow-100 text-yellow-800 border-yellow-300";
      case "INDUSTRIE": return "bg-cyan-100 text-cyan-800 border-cyan-300";
      default: return "bg-gray-100 text-gray-800 border-gray-300";
    }
  };

  const getExpertiseBadgeColor = (expertise: string) => {
    switch (expertise) {
      case "Senior": return "bg-purple-50 text-purple-700 border-purple-200";
      case "Expert": return "bg-green-50 text-green-700 border-green-200";
      case "Intermédiaire": return "bg-blue-50 text-blue-700 border-blue-200";
      case "Débutant": return "bg-orange-50 text-orange-700 border-orange-200";
      default: return "bg-gray-100 text-gray-800 border-gray-300";
    }
  };

  const formatDate = (dateString: string) => {
    if (!dateString || dateString === "" || dateString === "1970-01-01") {
      return t('badges.unspecified');
    }
    
    const date = new Date(dateString);
    if (isNaN(date.getTime())) {
      return t('badges.unspecified');
    }
    
    return new Intl.DateTimeFormat('fr-FR').format(date);
  };

  // CORRECTION: Gestion des fichiers avec prévisualisation améliorée
  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>, type: 'photo' | 'cv') => {
    if (e.target.files && e.target.files[0]) {
      const file = e.target.files[0];
      
      // Validation de la taille
      const maxSize = type === 'photo' ? 5 * 1024 * 1024 : 10 * 1024 * 1024;
      if (file.size > maxSize) {
        toast.error(t('admin.consultants.dialog.fileTooLarge', { maxSize: maxSize / (1024 * 1024) }));
        // CORRECTION: Reset de l'input
        e.target.value = '';
        return;
      }
      
      // Validation du type de fichier
      if (type === 'photo' && !file.type.startsWith('image/')) {
        toast.error(t('admin.consultants.dialog.invalidImage'));
        e.target.value = '';
        return;
      }
      
      if (type === 'cv' && !['application/pdf', 'application/msword', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'].includes(file.type)) {
        toast.error(t('admin.consultants.dialog.invalidCvFormat'));
        e.target.value = '';
        return;
      }
      
      // CORRECTION: Mise à jour correcte du formData
      setFormData(prev => ({ ...prev, [type]: file }));
      
      // Prévisualisation pour les images
      if (type === 'photo' && file.type.startsWith('image/')) {
        const reader = new FileReader();
        reader.onload = (e) => {
          setPreviewImage(e.target?.result as string);
        };
        reader.readAsDataURL(file);
      }
      
      // CORRECTION: Message de confirmation
      toast.success(type === 'photo' ? t('admin.consultants.dialog.photoSelected') : t('admin.consultants.dialog.cvSelected'));
    }
  };

  // CORRECTION: Fonction pour obtenir l'URL de l'image avec fallback amélioré
  const getImageUrl = (photo: string | undefined) => {
    if (!photo) return null;
    
    // Si c'est déjà une URL data (prévisualisation)
    if (photo.startsWith('data:')) {
      return photo;
    }
    
    // Si c'est une URL complète
    if (photo.startsWith('http')) {
      return photo;
    }
    
    // Si c'est un chemin relatif, construire l'URL complète
    if (photo.startsWith('/')) {
      return `http://localhost:8000${photo}`;
    }
    
    // Fallback pour les autres cas
    return `http://localhost:8000/media/${photo}`;
  };

  // CORRECTION: Fonction pour supprimer l'image
  const removeImage = () => {
    setFormData(prev => ({ ...prev, photo: null }));
    setPreviewImage(null);
    toast.success(t('admin.consultants.dialog.imageRemoved'));
  };

  return (
    <AdminLayout>
      <div className="space-y-6 p-6 bg-gradient-to-br from-slate-50 to-blue-50 min-h-screen">
        {/* En-tête avec statistiques */}
        <div className="bg-white rounded-2xl shadow-lg p-6 border border-gray-100">
          <div className="flex flex-col lg:flex-row justify-between items-start lg:items-center gap-6 mb-6">
            <div>
              <h1 className="text-3xl font-bold text-gray-800 mb-2">{t('admin.consultants.title')}</h1>
              <p className="text-gray-600">{t('admin.consultants.subtitle')}</p>
            </div>
            
            {/* Statistiques rapides */}
            <div className="grid grid-cols-2 lg:grid-cols-5 gap-4 w-full lg:w-auto">
              <Card className="border-blue-200 bg-blue-50">
                <CardContent className="p-4">
                  <div className="flex items-center space-x-2">
                    <UsersIcon className="h-5 w-5 text-blue-600" />
                    <div>
                      <p className="text-sm text-blue-600">{t('admin.consultants.stats.total')}</p>
                      <p className="text-xl font-bold text-blue-800">{stats.total}</p>
                    </div>
                  </div>
                </CardContent>
              </Card>
              
              <Card className="border-green-200 bg-green-50">
                <CardContent className="p-4">
                  <div className="flex items-center space-x-2">
                    <TrendingUpIcon className="h-5 w-5 text-green-600" />
                    <div>
                      <p className="text-sm text-green-600">{t('admin.consultants.stats.active')}</p>
                      <p className="text-xl font-bold text-green-800">{stats.active}</p>
                    </div>
                  </div>
                </CardContent>
              </Card>
              
              <Card className="border-emerald-200 bg-emerald-50">
                <CardContent className="p-4">
                  <div className="flex items-center space-x-2">
                    <AwardIcon className="h-5 w-5 text-emerald-600" />
                    <div>
                      <p className="text-sm text-emerald-600">{t('admin.consultants.stats.expert')}</p>
                      <p className="text-xl font-bold text-emerald-800">{stats.expert}</p>
                    </div>
                  </div>
                </CardContent>
              </Card>

              <Card className="border-purple-200 bg-purple-50">
                <CardContent className="p-4">
                  <div className="flex items-center space-x-2">
                    <StarIcon className="h-5 w-5 text-purple-600" />
                    <div>
                      <p className="text-sm text-purple-600">{t('admin.consultants.stats.senior')}</p>
                      <p className="text-xl font-bold text-purple-800">{stats.senior}</p>
                    </div>
                  </div>
                </CardContent>
              </Card>
              
              <Card className="border-orange-200 bg-orange-50">
                <CardContent className="p-4">
                  <div className="flex items-center space-x-2">
                    <UserCogIcon className="h-5 w-5 text-orange-600" />
                    <div>
                      <p className="text-sm text-orange-600">{t('admin.consultants.stats.pending')}</p>
                      <p className="text-xl font-bold text-orange-800">{pendingCount}</p>
                    </div>
                  </div>
                </CardContent>
              </Card>
            </div>
          </div>

          {/* Actions et recherche */}
          <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
            <div className="flex flex-col sm:flex-row gap-3">
              <Link to="/admin/pending-consultants">
                <Button variant="outline" className="flex items-center gap-2 border-orange-200 hover:bg-orange-50 transition-colors">
                  <UserCogIcon className="h-4 w-4 text-orange-600" />
                  <span className="text-orange-600">{t('admin.consultants.validationsButton')}</span>
                  {pendingCount > 0 && (
                    <Badge className="ml-1 bg-red-500 text-white">{pendingCount}</Badge>
                  )}
                </Button>
              </Link>
              <Button 
                onClick={fetchConsultants} 
                variant="outline" 
                className="flex items-center gap-2 border-gray-200 hover:bg-gray-50 transition-colors"
                disabled={loading}
              >
                <RefreshCwIcon className={`h-4 w-4 text-gray-600 ${loading ? 'animate-spin' : ''}`} />
                <span className="text-gray-600">{t('admin.consultants.refreshButton')}</span>
              </Button>
              <Button 
                className="bg-gradient-to-r from-blue-600 to-blue-700 hover:from-blue-700 hover:to-blue-800 transition-all duration-200 text-white shadow-lg" 
                onClick={() => openDialog()}
              >
                <PlusIcon className="h-4 w-4 mr-2" /> {t('admin.consultants.addConsultant')}
              </Button>
            </div>

            <div className="flex flex-col md:flex-row gap-4 w-full md:w-auto">
              <div className="relative flex-grow md:max-w-md">
                <SearchIcon className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400 h-4 w-4" />
                <Input
                  placeholder={t('admin.consultants.searchPlaceholder')}
                  value={searchTerm}
                  onChange={(e) => setSearchTerm(e.target.value)}
                  className="pl-10 border-gray-200 focus:border-blue-300 focus:ring focus:ring-blue-200 focus:ring-opacity-50 rounded-lg"
                />
              </div>
              
              <div className="flex gap-2">
                <Button 
                  variant={activeFilter === "all" ? "default" : "outline"}
                  onClick={() => setActiveFilter("all")}
                  className={activeFilter === "all" ? "bg-blue-600 text-white" : "border-gray-200"}
                >
                  {t('admin.consultants.filterAll')}
                </Button>
                <Button 
                  variant={activeFilter === "Actif" ? "default" : "outline"}
                  onClick={() => setActiveFilter("Actif")}
                  className={activeFilter === "Actif" ? "bg-green-600 text-white" : "border-gray-200"}
                >
                  {t('admin.consultants.filterActive')}
                </Button>
                <Button 
                  variant={activeFilter === "Inactif" ? "default" : "outline"}
                  onClick={() => setActiveFilter("Inactif")}
                  className={activeFilter === "Inactif" ? "bg-gray-600 text-white" : "border-gray-200"}
                >
                  {t('admin.consultants.filterInactive')}
                </Button>
              </div>
            </div>
          </div>
        </div>

        {/* Tableau des consultants */}
        <Card className="shadow-lg border-none bg-white rounded-2xl overflow-hidden">
          {loading ? (
            <div className="flex flex-col items-center justify-center py-20">
              <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-blue-600 mb-4"></div>
              <p className="text-gray-500 text-lg">{t('admin.consultants.loading')}</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader className="bg-gradient-to-r from-gray-50 to-blue-50">
                  <TableRow>
                    <TableHead className="font-semibold text-gray-700">{t('admin.consultants.table.consultant')}</TableHead>
                    <TableHead className="font-semibold text-gray-700">{t('admin.consultants.table.contact')}</TableHead>
                    <TableHead className="font-semibold text-gray-700">{t('admin.consultants.table.domain')}</TableHead>
                    <TableHead className="font-semibold text-gray-700">{t('admin.consultants.table.expertise')}</TableHead>
                    <TableHead className="font-semibold text-gray-700">{t('admin.consultants.table.status')}</TableHead>
                    <TableHead className="font-semibold text-gray-700">{t('admin.consultants.table.availability')}</TableHead>
                    <TableHead className="font-semibold text-gray-700 text-right">{t('admin.consultants.table.actions')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {filteredConsultants.length > 0 ? (
                    filteredConsultants.map((consultant) => (
                      <TableRow key={consultant.id} className="hover:bg-gradient-to-r hover:from-gray-50 hover:to-blue-50 transition-all duration-200">
                        <TableCell>
                          <div className="flex items-center gap-4">
                            <Avatar className="h-12 w-12 ring-2 ring-blue-100">
                              <AvatarImage 
                                src={getImageUrl(consultant.photo) || undefined} 
                                alt={`${consultant.prenom} ${consultant.nom}`}
                                onError={(e) => {
                                  (e.target as HTMLImageElement).style.display = 'none';
                                }}
                              />
                              <AvatarFallback className="bg-gradient-to-br from-blue-500 to-blue-600 text-white font-semibold">
                                {consultant.prenom.charAt(0)}{consultant.nom.charAt(0)}
                              </AvatarFallback>
                            </Avatar>
                            <div>
                              <p className="font-semibold text-gray-900">{consultant.prenom} {consultant.nom}</p>
                              <div className="flex items-center text-gray-500 text-sm">
                                <MapPinIcon className="h-3 w-3 mr-1" />
                                {consultant.ville || ""}, {consultant.pays}
                              </div>
                            </div>
                          </div>
                        </TableCell>
                        <TableCell>
                          <div className="text-sm space-y-1">
                            <div className="flex items-center text-gray-600">
                              <MailIcon className="h-3 w-3 mr-2 text-blue-500" />
                              <span className="truncate max-w-40">{consultant.email}</span>
                            </div>
                            <div className="flex items-center text-gray-600">
                              <PhoneIcon className="h-3 w-3 mr-2 text-green-500" />
                              {consultant.telephone}
                            </div>
                          </div>
                        </TableCell>
                        <TableCell>
                          <div className="space-y-2">
                            <Badge 
                              className={`px-3 py-1 rounded-full border ${getDomainBadgeColor(consultant.domaine_principal)}`}
                            >
                              {getDomainName(consultant.domaine_principal)}
                            </Badge>
                            {consultant.specialite && (
                              <p className="text-sm text-gray-600 font-medium">{consultant.specialite}</p>
                            )}
                          </div>
                        </TableCell>
                        <TableCell>
                          <div className="space-y-2">
                            <Badge 
                              className={`px-3 py-1 rounded-full border ${getExpertiseBadgeColor(consultant.expertise)}`}
                            >
                              <StarIcon className="h-3 w-3 mr-1" />
                              {consultant.expertise}
                            </Badge>
                            
                            {/* Affichage du score si disponible */}
                            {consultant.expertise_score && (
                              <div className="text-xs text-gray-500">
                                {t('admin.consultants.table.score')}: {consultant.expertise_score}/100
                              </div>
                            )}
                            
                            {/* Indicateur des années d'expérience */}
                            {consultant.annees_experience && (
                              <div className="text-xs text-gray-500">
                                {consultant.annees_experience} {t('admin.consultants.table.yearsExp')}
                              </div>
                            )}
                          </div>
                        </TableCell>
                        <TableCell>
                          <div className="flex items-center">
                            <div className={`w-2 h-2 rounded-full mr-2 ${
                              consultant.statut === "Actif" ? "bg-green-500" : "bg-gray-400"
                            }`}></div>
                            <Badge 
                              className={`px-3 py-1 rounded-full border ${
                                consultant.statut === "Actif" 
                                  ? "bg-green-50 text-green-700 border-green-200" 
                                  : "bg-gray-50 text-gray-700 border-gray-200"
                              }`}
                            >
                              {consultant.statut}
                            </Badge>
                          </div>
                        </TableCell>
                        <TableCell>
                          <div className="space-y-1">
                            <div className="flex items-center text-gray-600 text-sm">
                              <CalendarIcon className="h-3 w-3 mr-2 text-blue-500" />
                              <span>{t('admin.consultants.table.from')} {formatDate(consultant.date_debut_dispo)}</span>
                            </div>
                            <div className="flex items-center text-gray-600 text-sm">
                              <CalendarIcon className="h-3 w-3 mr-2 text-red-500" />
                              <span>{t('admin.consultants.table.to')} {formatDate(consultant.date_fin_dispo)}</span>
                            </div>
                          </div>
                        </TableCell>
                        <TableCell className="text-right">
                          <div className="flex justify-end gap-2">
                            <Button 
                              variant="outline" 
                              size="sm" 
                              className="h-8 px-3 border-amber-200 hover:bg-amber-50 transition-colors" 
                              onClick={() => openDialog(consultant)} 
                              title={t('admin.consultants.editTitle')}
                            >
                              <Edit2Icon className="w-4 h-4 text-amber-600" />
                            </Button>
                            <Button 
                              variant="outline" 
                              size="sm" 
                              className="h-8 px-3 border-red-200 hover:bg-red-50 transition-colors" 
                              onClick={() => openDeleteDialog(consultant)} 
                              title={t('admin.consultants.deleteTitle')}
                              disabled={isDeleting}
                            >
                              <Trash2Icon className="w-4 h-4 text-red-600" />
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    ))
                  ) : (
                    <TableRow>
                      <TableCell colSpan={7} className="text-center py-16">
                        <div className="flex flex-col items-center justify-center">
                          <div className="bg-gray-100 rounded-full p-6 mb-4">
                            <SearchIcon className="h-8 w-8 text-gray-400" />
                          </div>
                          {searchTerm ? (
                            <div>
                              <p className="text-gray-500 mb-3 text-lg">{t('admin.consultants.searchEmpty.title', { search: searchTerm })}</p>
                              <Button 
                                onClick={() => setSearchTerm("")}
                                variant="outline"
                                className="border-blue-200 text-blue-600 hover:bg-blue-50"
                              >
                                {t('admin.consultants.searchEmpty.clearButton')}
                              </Button>
                            </div>
                          ) : (
                            <div>
                              <p className="text-gray-500 mb-3 text-lg">{t('admin.consultants.empty.title')}</p>
                              <Button 
                                onClick={() => openDialog()}
                                className="bg-blue-600 hover:bg-blue-700 text-white"
                              >
                                <PlusIcon className="h-4 w-4 mr-2" />
                                {t('admin.consultants.empty.addButton')}
                              </Button>
                            </div>
                          )}
                        </div>
                      </TableCell>
                    </TableRow>
                  )}
                </TableBody>
              </Table>
            </div>
          )}
        </Card>
      </div>

      {/* Dialogue de formulaire */}
      <Dialog open={dialogOpen} onOpenChange={(open) => {
        setDialogOpen(open);
        if (!open) {
          setPreviewImage(null);
          setFormData({});
          setEditing(null);
          setValidationErrors({});
        }
      }}>
        <DialogContent className="max-w-5xl bg-white max-h-[90vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle className="text-2xl font-bold text-gray-800 flex items-center gap-2">
              {editing ? <Edit2Icon className="h-6 w-6" /> : <PlusIcon className="h-6 w-6" />}
              {editing ? t('admin.consultants.dialog.editTitle') : t('admin.consultants.dialog.addTitle')}
            </DialogTitle>
          </DialogHeader>
          
          <form onSubmit={handleSubmit} className="space-y-6 pt-2">
            {/* CORRECTION: Photo de profil avec prévisualisation améliorée */}
            <div className="flex flex-col items-center gap-4 p-4 bg-gray-50 rounded-lg">
              <Avatar className="h-32 w-32 ring-4 ring-blue-100">
                <AvatarImage 
                  src={previewImage || getImageUrl(editing?.photo) || undefined} 
                  alt={t('admin.consultants.dialog.profilePhoto')}
                  onError={(e) => {
                    (e.target as HTMLImageElement).style.display = 'none';
                  }}
                />
                <AvatarFallback className="bg-gradient-to-br from-blue-500 to-blue-600 text-white text-2xl">
                  {formData.prenom?.charAt(0) || ''}{formData.nom?.charAt(0) || ''}
                </AvatarFallback>
              </Avatar>
              <div className="text-center">
                <label className="block text-sm font-medium text-gray-700 mb-2">{t('admin.consultants.dialog.photoLabel')}</label>
                <div className="flex items-center gap-2">
                  <label className="cursor-pointer">
                    <input
                      type="file"
                      accept="image/*"
                      onChange={(e) => handleFileChange(e, 'photo')}
                      className="hidden"
                    />
                    <Button type="button" variant="outline" className="flex items-center gap-2" asChild>
                      <span>
                        <ImageIcon className="h-4 w-4" />
                        {formData.photo instanceof File ? t('admin.consultants.dialog.photoChange') : t('admin.consultants.dialog.photoChoose')}
                      </span>
                    </Button>
                  </label>
                  {(formData.photo || previewImage || (editing?.photo)) && (
                    <Button
                      type="button"
                      variant="ghost"
                      onClick={removeImage}
                      className="text-red-500 hover:text-red-700"
                    >
                      <XIcon className="h-4 w-4" />
                    </Button>
                  )}
                </div>
                {formData.photo instanceof File && (
                  <p className="text-xs text-green-600 mt-1">
                    ✓ {t('admin.consultants.dialog.newImageSelected')}: {formData.photo.name}
                  </p>
                )}
                <p className="text-xs text-gray-500 mt-1">
                  {t('admin.consultants.dialog.photoFormats')}
                </p>
                {validationErrors.photo && (
                  <p className="text-red-500 text-xs mt-1">{validationErrors.photo}</p>
                )}
              </div>
            </div>

            {/* Informations personnelles */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  {t('admin.consultants.dialog.firstNameLabel')} <span className="text-red-500">*</span>
                </label>
                <Input 
                  placeholder={t('admin.consultants.dialog.firstNameLabel')} 
                  value={formData.prenom || ''} 
                  onChange={(e) => setFormData({ ...formData, prenom: e.target.value })} 
                  required 
                  className={`border-gray-300 focus:border-blue-300 focus:ring focus:ring-blue-200 focus:ring-opacity-50 ${
                    validationErrors.prenom ? 'border-red-500' : ''
                  }`}
                />
                {validationErrors.prenom && (
                  <p className="text-red-500 text-xs mt-1">{validationErrors.prenom}</p>
                )}
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  {t('admin.consultants.dialog.lastNameLabel')} <span className="text-red-500">*</span>
                </label>
                <Input 
                  placeholder={t('admin.consultants.dialog.lastNameLabel')} 
                  value={formData.nom || ''} 
                  onChange={(e) => setFormData({ ...formData, nom: e.target.value })} 
                  required 
                  className={`border-gray-300 focus:border-blue-300 focus:ring focus:ring-blue-200 focus:ring-opacity-50 ${
                    validationErrors.nom ? 'border-red-500' : ''
                  }`}
                />
                {validationErrors.nom && (
                  <p className="text-red-500 text-xs mt-1">{validationErrors.nom}</p>
                )}
              </div>
            </div>

            {/* Contact */}
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  {t('admin.consultants.dialog.emailLabel')} <span className="text-red-500">*</span>
                </label>
                <div className="relative">
                  <MailIcon className="h-4 w-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
                  <Input 
                    type="email" 
                    placeholder="email@example.com" 
                    value={formData.email || ''} 
                    onChange={(e) => setFormData({ ...formData, email: e.target.value })} 
                    required 
                    className={`pl-10 border-gray-300 focus:border-blue-300 focus:ring focus:ring-blue-200 focus:ring-opacity-50 ${
                      validationErrors.email ? 'border-red-500' : ''
                    }`}
                  />
                </div>
                {validationErrors.email && (
                  <p className="text-red-500 text-xs mt-1">{validationErrors.email}</p>
                )}
              </div>
              
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  {t('admin.consultants.dialog.phoneLabel')} <span className="text-red-500">*</span>
                </label>
                <div className="relative">
                  <PhoneIcon className="h-4 w-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
                  <Input 
                    placeholder="+222 XX XX XX XX" 
                    value={formData.telephone || ''} 
                    onChange={(e) => setFormData({ ...formData, telephone: e.target.value })} 
                    required 
                    className={`pl-10 border-gray-300 focus:border-blue-300 focus:ring focus:ring-blue-200 focus:ring-opacity-50 ${
                      validationErrors.telephone ? 'border-red-500' : ''
                    }`}
                  />
                </div>
                {validationErrors.telephone && (
                  <p className="text-red-500 text-xs mt-1">{validationErrors.telephone}</p>
                )}
              </div>
            </div>

            {/* Localisation */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  {t('admin.consultants.dialog.countryLabel')} <span className="text-red-500">*</span>
                </label>
                <div className="relative">
                  <MapPinIcon className="h-4 w-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
                  <Input 
                    placeholder="Mauritanie"
                    value={formData.pays || ''} 
                    onChange={(e) => setFormData({ ...formData, pays: e.target.value })} 
                    required 
                    className={`pl-10 border-gray-300 focus:border-blue-300 focus:ring focus:ring-blue-200 focus:ring-opacity-50 ${
                      validationErrors.pays ? 'border-red-500' : ''
                    }`}
                  />
                </div>
                {validationErrors.pays && (
                  <p className="text-red-500 text-xs mt-1">{validationErrors.pays}</p>
                )}
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">{t('admin.consultants.dialog.cityLabel')}</label>
                <Input 
                  placeholder="Nouakchott" 
                  value={formData.ville || ''} 
                  onChange={(e) => setFormData({ ...formData, ville: e.target.value })} 
                  className="border-gray-300 focus:border-blue-300 focus:ring focus:ring-blue-200 focus:ring-opacity-50"
                />
              </div>
            </div>

            {/* Disponibilité */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  {t('admin.consultants.dialog.availabilityStartLabel')} <span className="text-red-500">*</span>
                </label>
                <div className="relative">
                  <CalendarIcon className="h-4 w-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
                  <Input 
                    type="date" 
                    value={formData.date_debut_dispo || ''} 
                    onChange={(e) => setFormData({ ...formData, date_debut_dispo: e.target.value })} 
                    required 
                    className={`pl-10 border-gray-300 focus:border-blue-300 focus:ring focus:ring-blue-200 focus:ring-opacity-50 ${
                      validationErrors.disponibilite ? 'border-red-500' : ''
                    }`}
                  />
                </div>
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  {t('admin.consultants.dialog.availabilityEndLabel')} <span className="text-red-500">*</span>
                </label>
                <div className="relative">
                  <CalendarIcon className="h-4 w-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
                  <Input 
                    type="date" 
                    value={formData.date_fin_dispo || ''} 
                    onChange={(e) => setFormData({ ...formData, date_fin_dispo: e.target.value })} 
                    required 
                    className={`pl-10 border-gray-300 focus:border-blue-300 focus:ring focus:ring-blue-200 focus:ring-opacity-50 ${
                      validationErrors.disponibilite ? 'border-red-500' : ''
                    }`}
                  />
                </div>
              </div>
              {validationErrors.disponibilite && (
                <div className="col-span-2">
                  <p className="text-red-500 text-xs">{validationErrors.disponibilite}</p>
                </div>
              )}
            </div>

            {/* Expertise professionelle */}
            <div className="space-y-4 p-4 bg-blue-50 rounded-lg border border-blue-200">
              <h3 className="text-lg font-semibold text-blue-900 flex items-center gap-2">
                <TrendingUpIcon className="h-5 w-5" />
                {t('admin.consultants.dialog.expertiseSection')}
              </h3>
              
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    {t('admin.consultants.dialog.domainLabel')} <span className="text-red-500">*</span>
                  </label>
                  <div className="relative">
                    <BriefcaseIcon className="h-4 w-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
                    <Select 
                      value={formData.domaine_principal || 'DIGITAL'} 
                      onValueChange={(value) => setFormData({ ...formData, domaine_principal: value })}
                    >
                      <SelectTrigger className="pl-10 border-gray-300 focus:border-blue-300">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {DOMAINS.map(domain => (
                          <SelectItem key={domain.value} value={domain.value}>{domain.label}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                </div>
                
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    {t('admin.consultants.dialog.yearsExperienceLabel')}
                  </label>
                  <div className="relative">
                    <BriefcaseIcon className="h-4 w-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
                    <Input 
                      type="number"
                      min="0"
                      max="50"
                      placeholder={t('admin.consultants.dialog.yearsExperienceLabel')} 
                      value={formData.annees_experience || ''} 
                      onChange={(e) => setFormData({ ...formData, annees_experience: parseInt(e.target.value) || 0 })} 
                      className="pl-10 border-gray-300 focus:border-blue-300 focus:ring focus:ring-blue-200 focus:ring-opacity-50"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    {t('admin.consultants.dialog.formationLevelLabel')}
                  </label>
                  <div className="relative">
                    <GraduationCapIcon className="h-4 w-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
                    <Select 
                      value={formData.formation_niveau || 'BAC+3'} 
                      onValueChange={(value) => setFormData({ ...formData, formation_niveau: value })}
                    >
                      <SelectTrigger className="pl-10 border-gray-300 focus:border-blue-300">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {FORMATION_LEVELS.map(level => (
                          <SelectItem key={level.value} value={level.value}>{level.label}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                </div>

                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    {t('admin.consultants.dialog.certificationsLabel')}
                  </label>
                  <div className="relative">
                    <AwardIcon className="h-4 w-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
                    <Input 
                      type="number"
                      min="0"
                      max="20"
                      placeholder={t('admin.consultants.dialog.certificationsLabel')} 
                      value={formData.certifications_count || ''} 
                      onChange={(e) => setFormData({ ...formData, certifications_count: parseInt(e.target.value) || 0 })} 
                      className="pl-10 border-gray-300 focus:border-blue-300 focus:ring focus:ring-blue-200 focus:ring-opacity-50"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    {t('admin.consultants.dialog.projectsLabel')}
                  </label>
                  <div className="relative">
                    <BriefcaseIcon className="h-4 w-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
                    <Input 
                      type="number"
                      min="0"
                      max="100"
                      placeholder={t('admin.consultants.dialog.projectsLabel')} 
                      value={formData.projets_realises || ''} 
                      onChange={(e) => setFormData({ ...formData, projets_realises: parseInt(e.target.value) || 0 })} 
                      className="pl-10 border-gray-300 focus:border-blue-300 focus:ring focus:ring-blue-200 focus:ring-opacity-50"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    {t('admin.consultants.dialog.specialityLabel')} <span className="text-red-500">*</span>
                  </label>
                  <Input 
                    placeholder={t('admin.consultants.dialog.specialityPlaceholder')} 
                    value={formData.specialite || ''} 
                    onChange={(e) => setFormData({ ...formData, specialite: e.target.value })} 
                    required 
                    className={`border-gray-300 focus:border-blue-300 focus:ring focus:ring-blue-200 focus:ring-opacity-50 ${
                      validationErrors.specialite ? 'border-red-500' : ''
                    }`}
                  />
                  {validationErrors.specialite && (
                    <p className="text-red-500 text-xs mt-1">{validationErrors.specialite}</p>
                  )}
                </div>
              </div>

              {/* Expériences spécialisées */}
              <div className="space-y-3">
                <label className="block text-sm font-medium text-gray-700">
                  {t('admin.consultants.dialog.specializedExperiences')}
                </label>
                
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="flex items-center space-x-2">
                    <Checkbox
                      id="leadership"
                      checked={formData.leadership_experience || false}
                      onCheckedChange={(checked) => setFormData({
                        ...formData, 
                        leadership_experience: checked as boolean
                      })}
                    />
                    <Label htmlFor="leadership" className="text-sm">
                      {t('admin.consultants.dialog.leadershipLabel')}
                    </Label>
                  </div>
                  
                  <div className="flex items-center space-x-2">
                    <Checkbox
                      id="international"
                      checked={formData.international_experience || false}
                      onCheckedChange={(checked) => setFormData({
                        ...formData, 
                        international_experience: checked as boolean
                      })}
                    />
                    <Label htmlFor="international" className="text-sm">
                      {t('admin.consultants.dialog.internationalLabel')}
                    </Label>
                  </div>
                </div>
              </div>
            </div>

            {/* Mot de passe pour nouveaux consultants */}
            {!editing && (
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  {t('admin.consultants.dialog.passwordLabel')} <span className="text-red-500">*</span>
                </label>
                <Input 
                  type="password" 
                  placeholder={t('admin.consultants.dialog.passwordLabel')}
                  value={formData.password || ''}
                  onChange={(e) => setFormData({ ...formData, password: e.target.value })} 
                  required={!editing}
                  className={`border-gray-300 focus:border-blue-300 focus:ring focus:ring-blue-200 focus:ring-opacity-50 ${
                    validationErrors.password ? 'border-red-500' : ''
                  }`}
                />
                {validationErrors.password && (
                  <p className="text-red-500 text-xs mt-1">{validationErrors.password}</p>
                )}
              </div>
            )}

            {/* CV */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                {t('admin.consultants.dialog.cvLabel')} {!editing && <span className="text-red-500">*</span>}
              </label>
              <div className="flex items-center gap-2">
                <label className="cursor-pointer flex-1">
                  <input
                    type="file"
                    accept=".pdf,.doc,.docx"
                    onChange={(e) => handleFileChange(e, 'cv')}
                    className="hidden"
                    required={!editing}
                  />
                  <div className="border-2 border-dashed border-gray-300 rounded-lg p-4 hover:border-blue-300 transition-colors">
                    <div className="flex items-center justify-center gap-2">
                      <FileTextIcon className="h-5 w-5 text-gray-400" />
                      <span className="text-sm text-gray-600">
                        {formData.cv instanceof File 
                          ? formData.cv.name 
                          : formData.cv 
                            ? t('admin.consultants.dialog.cvExisting') 
                            : t('admin.consultants.dialog.cvChoose')}
                      </span>
                    </div>
                  </div>
                </label>
                {formData.cv && (
                  <Button
                    type="button"
                    variant="ghost"
                    onClick={() => setFormData({ ...formData, cv: null })}
                    className="text-red-500 hover:text-red-700"
                  >
                    <XIcon className="h-4 w-4" />
                  </Button>
                )}
              </div>
              <p className="text-xs text-gray-500 mt-1">
                {t('admin.consultants.dialog.cvFormats')}
              </p>
              {validationErrors.cv && (
                <p className="text-red-500 text-xs mt-1">{validationErrors.cv}</p>
              )}
            </div>

            <DialogFooter className="mt-8 flex justify-end gap-3 pt-6 border-t border-gray-100">
              <Button 
                type="button" 
                variant="outline" 
                onClick={() => setDialogOpen(false)}
                className="border-gray-300 text-gray-700 hover:bg-gray-50"
                disabled={isSubmitting}
              >
                {t('admin.consultants.dialog.cancelButton')}
              </Button>
              <Button 
                type="submit"
                className="bg-gradient-to-r from-blue-600 to-blue-700 hover:from-blue-700 hover:to-blue-800 text-white"
                disabled={isSubmitting}
              >
                {isSubmitting ? (
                  <div className="flex items-center gap-2">
                    <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-white"></div>
                    {editing ? t('admin.consultants.dialog.updating') : t('admin.consultants.dialog.creating')}
                  </div>
                ) : (
                  editing ? t('admin.consultants.dialog.updateButton') : t('admin.consultants.dialog.saveButton')
                )}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Dialogue de confirmation de suppression */}
      <AlertDialog open={deleteDialogOpen} onOpenChange={(open) => {
        if (!isDeleting) {
          setDeleteDialogOpen(open);
        }
      }}>
        <AlertDialogContent className="bg-white rounded-2xl">
          <AlertDialogHeader>
            <AlertDialogTitle className="text-xl font-bold text-gray-800 flex items-center gap-2">
              <Trash2Icon className="h-6 w-6 text-red-500" />
              {t('admin.consultants.delete.title')}
            </AlertDialogTitle>
            <AlertDialogDescription className="text-gray-600">
              {t('admin.consultants.delete.description', { name: `${consultantToDelete?.prenom} ${consultantToDelete?.nom}` })}
              <br /><br />
              <div className="bg-red-50 border border-red-200 rounded-lg p-3 mt-2">
                <p className="text-red-800 text-sm font-medium">{t('admin.consultants.delete.warning')}</p>
                <p className="text-red-700 text-sm mt-1">
                  {t('admin.consultants.delete.warningDetails')}
                </p>
                <ul className="text-red-700 text-sm mt-2 list-disc list-inside space-y-1">
                  <li>{t('admin.consultants.delete.items.profile')}</li>
                  <li>{t('admin.consultants.delete.items.skills')}</li>
                  <li>{t('admin.consultants.delete.items.history')}</li>
                  <li>{t('admin.consultants.delete.items.notifications')}</li>
                </ul>
              </div>
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter className="gap-3">
            <AlertDialogCancel 
              className="border-gray-300 text-gray-700 hover:bg-gray-50"
              disabled={isDeleting}
            >
              {t('admin.consultants.delete.cancelButton')}
            </AlertDialogCancel>
            <AlertDialogAction 
              onClick={handleDelete}
              className="bg-red-600 hover:bg-red-700 text-white"
              disabled={isDeleting}
            >
              {isDeleting ? (
                <div className="flex items-center gap-2">
                  <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-white"></div>
                  {t('admin.consultants.delete.deleting')}
                </div>
              ) : (
                <>
                  <Trash2Icon className="h-4 w-4 mr-2" />
                  {t('admin.consultants.delete.confirmButton')}
                </>
              )}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </AdminLayout>
  );
};

export default Consultants;