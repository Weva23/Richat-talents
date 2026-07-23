import React, { useState, useEffect } from "react";
import { useTranslation } from "react-i18next";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import AdminLayout from "@/components/admin/AdminLayout";
import { 
  CheckIcon, 
  RefreshCwIcon, 
  SearchIcon, 
  ArrowLeftIcon, 
  XIcon, 
  ClockIcon, 
  UserCheckIcon,
  UserXIcon,
  MapPinIcon,
  MailIcon,
  PhoneIcon,
  CalendarIcon,
  BriefcaseIcon,
  StarIcon,
  AlertTriangleIcon,
  FileTextIcon
} from "lucide-react";
import { toast } from "sonner";
import axios from "axios";
import { useNavigate } from "react-router-dom";

interface Consultant {
  id: number;
  nom: string;
  prenom: string;
  firstName?: string;
  lastName?: string;
  email: string;
  telephone: string;
  phone?: string;
  pays: string;
  country?: string;
  ville?: string;
  city?: string;
  domaine_principal: string;
  specialite: string;
  date_debut_dispo: string;
  date_fin_dispo: string;
  startAvailability?: string;
  endAvailability?: string;
  expertise: string;
  photo?: string;
  cv?: string;
  skills?: string;
  statut?: string;
  is_validated: boolean;
  created_at?: string;
  updated_at?: string;
  // Nouveaux champs d'expertise
  annees_experience?: number;
  formation_niveau?: string;
  certifications_count?: number;
  projets_realises?: number;
  leadership_experience?: boolean;
  international_experience?: boolean;
  expertise_score?: number;
}

const API_URL = "http://localhost:8000/api";

const PendingConsultants = () => {
  const { t } = useTranslation();
  const [consultants, setConsultants] = useState<Consultant[]>([]);
  const [searchTerm, setSearchTerm] = useState("");
  const [loading, setLoading] = useState(true);
  const [validating, setValidating] = useState<number | null>(null);
  const [rejecting, setRejecting] = useState<number | null>(null);
  const [validatedId, setValidatedId] = useState<number | null>(null);
  const [selectedConsultant, setSelectedConsultant] = useState<Consultant | null>(null);
  const [rejectDialogOpen, setRejectDialogOpen] = useState(false);
  const navigate = useNavigate();

  const fetchPendingConsultants = async () => {
    try {
      setLoading(true);
      console.log("🔄 Récupération des consultants en attente...");
      
      // Utiliser l'endpoint sécurisé
      const response = await axios.get(`${API_URL}/admin/consultants/pending/`);
      
      console.log("📊 Réponse API:", response.data);
      
      if (response.data.success && Array.isArray(response.data.data)) {
        const consultantsData = response.data.data.map((consultant: any) => ({
          id: consultant.id,
          nom: consultant.nom || consultant.lastName || '',
          prenom: consultant.prenom || consultant.firstName || '',
          firstName: consultant.firstName || consultant.prenom || '',
          lastName: consultant.lastName || consultant.nom || '',
          email: consultant.email || '',
          telephone: consultant.telephone || consultant.phone || '',
          phone: consultant.phone || consultant.telephone || '',
          pays: consultant.pays || consultant.country || '',
          country: consultant.country || consultant.pays || '',
          ville: consultant.ville || consultant.city || '',
          city: consultant.city || consultant.ville || '',
          domaine_principal: consultant.domaine_principal || 'DIGITAL',
          specialite: consultant.specialite || '',
          date_debut_dispo: consultant.date_debut_dispo || consultant.startAvailability || '',
          date_fin_dispo: consultant.date_fin_dispo || consultant.endAvailability || '',
          startAvailability: consultant.startAvailability || consultant.date_debut_dispo || '',
          endAvailability: consultant.endAvailability || consultant.date_fin_dispo || '',
          expertise: consultant.expertise || 'Débutant',
          photo: consultant.photo || null,
          cv: consultant.cv || null,
          skills: consultant.skills || '',
          statut: consultant.statut || 'En_attente',
          is_validated: consultant.is_validated || false,
          created_at: consultant.created_at || null,
          updated_at: consultant.updated_at || null,
          // Nouveaux champs avec valeurs par défaut
          annees_experience: consultant.annees_experience || 0,
          formation_niveau: consultant.formation_niveau || 'BAC+3',
          certifications_count: consultant.certifications_count || 0,
          projets_realises: consultant.projets_realises || 0,
          leadership_experience: consultant.leadership_experience || false,
          international_experience: consultant.international_experience || false,
          expertise_score: consultant.expertise_score || null
        }));
        
        setConsultants(consultantsData);
        console.log(`✅ ${consultantsData.length} consultants en attente chargés`);
        
        if (consultantsData.length === 0) {
          toast.info(t('admin.pendingConsultants.noPending'));
        } else {
          toast.success(`${consultantsData.length} ${t('admin.pendingConsultants.toast.loaded')}`);
        }
      } else {
        console.error("❌ Format de réponse inattendu:", response.data);
        setConsultants([]);
        toast.error(t('admin.consultants.invalidData'));
      }
    } catch (error) {
      console.error("❌ Erreur lors du chargement des consultants en attente:", error);
      if (axios.isAxiosError(error)) {
        if (error.response?.status === 404) {
          toast.error(t('admin.pendingConsultants.toast.endpointNotFound'));
        } else if (error.response?.status === 500) {
          toast.error(t('admin.pendingConsultants.toast.serverError'));
        } else {
          toast.error(`${t('admin.pendingConsultants.toast.connectionError')}: ${error.response?.status || 'Unknown'}`);
        }
      } else {
        toast.error(t('admin.pendingConsultants.toast.connectionError'));
      }
      setConsultants([]);
    } finally {
      setLoading(false);
    }
  };

  const handleValidate = async (id: number) => {
    if (validating !== null || rejecting !== null) return;
    
    try {
      setValidating(id);
      const consultant = consultants.find(c => c.id === id);
      const consultantName = consultant ? `${consultant.prenom || consultant.firstName} ${consultant.nom || consultant.lastName}` : `Consultant ${id}`;
      
      console.log(`🔄 Validation de ${consultantName} (ID: ${id})`);
      
      const loadingToast = toast.loading(`${t('admin.pendingConsultants.toast.validating')} ${consultantName}...`);
      
      const response = await axios.put(`${API_URL}/admin/consultants/validate/${id}/`);
      
      if (response.status >= 200 && response.status < 300) {
        setConsultants(prev => prev.filter(c => c.id !== id));
        toast.dismiss(loadingToast);
        toast.success(`${t('admin.pendingConsultants.validateSuccess')} ${consultantName}`);
        setValidatedId(id);
        
        console.log(`✅ Consultant ${consultantName} validé avec succès`);
        
        // Auto-hide success notification after 3 seconds
        setTimeout(() => setValidatedId(null), 3000);
      } else {
        toast.dismiss(loadingToast);
        toast.error(t('admin.pendingConsultants.validateError'));
      }
    } catch (error) {
      console.error("❌ Erreur lors de la validation:", error);
      
      if (axios.isAxiosError(error) && error.response) {
        const errorMessage = error.response.data.error || t('admin.pendingConsultants.validateError');
        toast.error(`${t('admin.pendingConsultants.toast.error')}: ${errorMessage}`);
      } else {
        toast.error(t('admin.pendingConsultants.validateError'));
      }
    } finally {
      setValidating(null);
    }
  };

  const handleReject = async () => {
    if (!selectedConsultant || rejecting !== null || validating !== null) return;
    
    try {
      setRejecting(selectedConsultant.id);
      const consultantName = `${selectedConsultant.prenom || selectedConsultant.firstName} ${selectedConsultant.nom || selectedConsultant.lastName}`;
      
      console.log(`🔄 Rejet de ${consultantName} (ID: ${selectedConsultant.id})`);
      
      // Fermer le dialogue immédiatement
      setRejectDialogOpen(false);
      
      const loadingToast = toast.loading(`${t('admin.pendingConsultants.toast.rejecting')} ${consultantName}...`);
      
      // Note: Utiliser l'endpoint DELETE pour rejeter
      const response = await axios.delete(`${API_URL}/admin/consultants/${selectedConsultant.id}/`);
      
      if (response.status >= 200 && response.status < 300) {
        setConsultants(prev => prev.filter(c => c.id !== selectedConsultant.id));
        toast.dismiss(loadingToast);
        toast.success(`${t('admin.pendingConsultants.rejectSuccess')} ${consultantName}`);
        
        console.log(`✅ Consultant ${consultantName} rejeté avec succès`);
      } else {
        toast.dismiss(loadingToast);
        toast.error(t('admin.pendingConsultants.rejectError'));
      }
    } catch (error) {
      console.error("❌ Erreur lors du rejet:", error);
      
      if (axios.isAxiosError(error) && error.response) {
        const errorMessage = error.response.data.error || t('admin.pendingConsultants.rejectError');
        toast.error(`${t('admin.pendingConsultants.toast.error')}: ${errorMessage}`);
      } else {
        toast.error(t('admin.pendingConsultants.rejectError'));
      }
    } finally {
      setRejecting(null);
      setSelectedConsultant(null);
    }
  };

  const openRejectDialog = (consultant: Consultant) => {
    setSelectedConsultant(consultant);
    setRejectDialogOpen(true);
  };

  useEffect(() => {
    fetchPendingConsultants();
  }, []);

  const filteredConsultants = consultants.filter(
    (c) =>
      (c.prenom && c.prenom.toLowerCase().includes(searchTerm.toLowerCase())) ||
      (c.nom && c.nom.toLowerCase().includes(searchTerm.toLowerCase())) ||
      (c.firstName && c.firstName.toLowerCase().includes(searchTerm.toLowerCase())) ||
      (c.lastName && c.lastName.toLowerCase().includes(searchTerm.toLowerCase())) ||
      (c.email && c.email.toLowerCase().includes(searchTerm.toLowerCase())) ||
      (c.specialite && c.specialite.toLowerCase().includes(searchTerm.toLowerCase()))
  );

  const getDomainName = (code: string) => {
    switch (code) {
      case "DIGITAL": return t('domains.DIGITAL');
      case "FINANCE": return t('domains.FINANCE');
      case "ENERGIE": return t('domains.ENERGIE');
      case "INDUSTRIE": return t('domains.INDUSTRIE');
      default: return code || t('domains.default');
    }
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
      case "Débutant": return "bg-sky-50 text-sky-700 border-sky-200";
      case "Junior": return "bg-green-50 text-green-700 border-green-200";
      case "Intermédiaire": return "bg-amber-50 text-amber-700 border-amber-200";
      case "Expert": return "bg-blue-50 text-blue-700 border-blue-200";
      case "Senior": return "bg-purple-50 text-purple-700 border-purple-200";
      default: return "bg-gray-100 text-gray-800 border-gray-300";
    }
  };

  const formatDate = (dateString?: string | null) => {
    if (!dateString || dateString === "" || dateString === "1970-01-01") {
      return t('badges.unspecified');
    }
    
    try {
      const date = new Date(dateString);
      if (isNaN(date.getTime())) {
        return t('badges.unspecified');
      }
      
      return new Intl.DateTimeFormat('fr-FR').format(date);
    } catch {
      return t('badges.unspecified');
    }
  };

  const getImageUrl = (photo?: string | null) => {
    if (!photo) return null;
    
    if (photo.startsWith('http')) {
      return photo;
    }
    
    if (photo.startsWith('/')) {
      return `http://localhost:8000${photo}`;
    }
    
    return `http://localhost:8000/media/${photo}`;
  };

  const getExpertiseScore = (consultant: Consultant) => {
    if (consultant.expertise_score) {
      return Math.round(consultant.expertise_score);
    }
    
    // Calcul approximatif basé sur les données disponibles
    let score = 0;
    if (consultant.annees_experience) {
      score += Math.min(consultant.annees_experience * 5, 40);
    }
    if (consultant.certifications_count) {
      score += Math.min(consultant.certifications_count * 10, 30);
    }
    if (consultant.projets_realises) {
      score += Math.min(consultant.projets_realises * 3, 20);
    }
    if (consultant.leadership_experience) score += 5;
    if (consultant.international_experience) score += 5;
    
    return Math.min(score, 100);
  };

  return (
    <AdminLayout>
      <div className="space-y-6 p-6 bg-gradient-to-br from-slate-50 to-blue-50 min-h-screen">
        {/* En-tête */}
        <div className="bg-white rounded-2xl shadow-lg p-6 border border-gray-100">
          <div className="flex flex-col lg:flex-row justify-between items-start lg:items-center gap-6">
            <div className="flex items-center gap-4">
              <Button 
                variant="ghost" 
                size="sm" 
                onClick={() => navigate("/admin/consultants")}
                className="p-2 h-10 w-10 rounded-full border border-gray-200 hover:bg-gray-50 transition-colors"
              >
                <ArrowLeftIcon className="h-5 w-5 text-gray-600" />
              </Button>
              <div>
                <h1 className="text-3xl font-bold text-gray-800 mb-2 flex items-center gap-3">
                  <ClockIcon className="h-8 w-8 text-orange-500" />
                  {t('admin.pendingConsultants.title')}
                </h1>
                <p className="text-gray-600">
                  {t('admin.pendingConsultants.subtitle', { count: filteredConsultants.length })}
                </p>
              </div>
            </div>
          </div>

          {/* Barre de recherche et actions */}
          <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4 mt-6">
            <div className="relative flex-grow max-w-md">
              <SearchIcon className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400 h-4 w-4" />
              <Input
                placeholder={t('admin.pendingConsultants.searchPlaceholder')}
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                className="pl-10 border-gray-200 focus:border-blue-300 focus:ring focus:ring-blue-200 focus:ring-opacity-50 rounded-lg"
              />
            </div>
            
            <Button 
              onClick={fetchPendingConsultants} 
              variant="outline"
              className="flex items-center gap-2 border-gray-200 hover:bg-gray-50 transition-colors"
              disabled={loading}
            >
              <RefreshCwIcon className={`h-4 w-4 text-gray-600 ${loading ? 'animate-spin' : ''}`} />
              <span className="text-gray-600">{t('admin.pendingConsultants.refreshButton')}</span>
            </Button>
          </div>
        </div>

        {/* Contenu principal */}
        <Card className="shadow-lg border-none bg-white rounded-2xl overflow-hidden">
          {loading ? (
            <div className="flex flex-col items-center justify-center py-20">
              <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-blue-600 mb-4"></div>
              <p className="text-gray-500 text-lg">{t('admin.pendingConsultants.loading')}</p>
            </div>
          ) : filteredConsultants.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-20">
              <div className="bg-gray-100 rounded-full p-6 mb-4">
                {searchTerm ? (
                  <SearchIcon className="h-8 w-8 text-gray-400" />
                ) : (
                  <UserCheckIcon className="h-8 w-8 text-gray-400" />
                )}
              </div>
              {searchTerm ? (
                <div className="text-center">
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
                <div className="text-center">
                  <p className="text-gray-500 mb-3 text-lg">{t('admin.pendingConsultants.noPending')}</p>
                  <Button 
                    onClick={() => navigate("/admin/consultants")}
                    className="bg-blue-600 hover:bg-blue-700 text-white"
                  >
                    {t('admin.pendingConsultants.backButton')}
                  </Button>
                </div>
              )}
            </div>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader className="bg-gradient-to-r from-gray-50 to-blue-50">
                  <TableRow>
                    <TableHead className="font-semibold text-gray-700">{t('admin.pendingConsultants.table.consultant')}</TableHead>
                    <TableHead className="font-semibold text-gray-700">{t('admin.pendingConsultants.table.contact')}</TableHead>
                    <TableHead className="font-semibold text-gray-700">{t('admin.pendingConsultants.table.domain')}</TableHead>
                    <TableHead className="font-semibold text-gray-700">{t('admin.pendingConsultants.table.expertise')}</TableHead>
                    <TableHead className="font-semibold text-gray-700">{t('admin.pendingConsultants.table.availability')}</TableHead>
                    <TableHead className="font-semibold text-gray-700 text-right">{t('admin.pendingConsultants.table.actions')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {filteredConsultants.map((consultant) => (
                    <TableRow 
                      key={consultant.id} 
                      className="hover:bg-gradient-to-r hover:from-gray-50 hover:to-blue-50 transition-all duration-200"
                    >
                      <TableCell>
                        <div className="flex items-center gap-4">
                          <div className="relative">
                            <Avatar className="h-12 w-12 ring-2 ring-orange-100">
                              <AvatarImage 
                                src={getImageUrl(consultant.photo) || undefined} 
                                alt={`${consultant.prenom || consultant.firstName} ${consultant.nom || consultant.lastName}`}
                                onError={(e) => {
                                  (e.target as HTMLImageElement).style.display = 'none';
                                }}
                              />
                              <AvatarFallback className="bg-gradient-to-br from-orange-500 to-orange-600 text-white font-semibold">
                                {(consultant.prenom || consultant.firstName || '').charAt(0)}{(consultant.nom || consultant.lastName || '').charAt(0)}
                              </AvatarFallback>
                            </Avatar>
                            <div className="absolute -top-1 -right-1 bg-orange-500 text-white rounded-full p-1">
                              <ClockIcon className="h-3 w-3" />
                            </div>
                          </div>
                          <div>
                            <p className="font-semibold text-gray-900">
                              {consultant.prenom || consultant.firstName} {consultant.nom || consultant.lastName}
                            </p>
                            <div className="flex items-center text-gray-500 text-sm">
                              <MapPinIcon className="h-3 w-3 mr-1" />
                              {consultant.ville || consultant.city || ""}, {consultant.pays || consultant.country}
                            </div>
                            {/* Score d'expertise */}
                            <div className="flex items-center text-xs text-gray-400 mt-1">
                              <StarIcon className="h-3 w-3 mr-1" />
                              {t('admin.pendingConsultants.fields.score', { score: getExpertiseScore(consultant) })}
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
                            {consultant.telephone || consultant.phone}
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
                          {consultant.skills && (
                            <p className="text-xs text-gray-500 truncate max-w-32" title={consultant.skills}>
                              {consultant.skills}
                            </p>
                          )}
                        </div>
                      </TableCell>
                      
                      <TableCell>
                        <div className="space-y-1">
                          <Badge 
                            className={`px-3 py-1 rounded-full border ${getExpertiseBadgeColor(consultant.expertise)}`}
                          >
                            <StarIcon className="h-3 w-3 mr-1" />
                            {consultant.expertise}
                          </Badge>
                          {consultant.annees_experience && consultant.annees_experience > 0 && (
                            <p className="text-xs text-gray-500">
                              {t('admin.pendingConsultants.fields.experience', { years: consultant.annees_experience })}
                            </p>
                          )}
                        </div>
                      </TableCell>
                      
                      <TableCell>
                        <div className="space-y-1">
                          <div className="flex items-center text-gray-600 text-sm">
                            <CalendarIcon className="h-3 w-3 mr-2 text-blue-500" />
                            <span>{t('admin.pendingConsultants.fields.from', { date: formatDate(consultant.date_debut_dispo || consultant.startAvailability) })}</span>
                          </div>
                          <div className="flex items-center text-gray-600 text-sm">
                            <CalendarIcon className="h-3 w-3 mr-2 text-red-500" />
                            <span>{t('admin.pendingConsultants.fields.to', { date: formatDate(consultant.date_fin_dispo || consultant.endAvailability) })}</span>
                          </div>
                        </div>
                      </TableCell>
                      
                      <TableCell className="text-right">
                        <div className="flex justify-end gap-2">
                          {consultant.cv && (
                            <Button 
                              variant="outline" 
                              size="sm" 
                              className="h-8 px-3 border-blue-200 hover:bg-blue-50 transition-colors" 
                              onClick={() => window.open(getImageUrl(consultant.cv), '_blank')}
                              title={t('admin.pendingConsultants.fields.downloadCv')}
                            >
                              <FileTextIcon className="w-4 h-4 text-blue-600" />
                            </Button>
                          )}
                          
                          <Button 
                            variant="outline" 
                            size="sm" 
                            className="h-8 px-3 border-green-200 hover:bg-green-50 transition-colors" 
                            onClick={() => handleValidate(consultant.id)}
                            disabled={validating !== null || rejecting !== null}
                            title={t('admin.pendingConsultants.fields.validate')}
                          >
                            {validating === consultant.id ? (
                              <div className="animate-spin h-4 w-4 border-2 border-green-600 border-t-transparent rounded-full"></div>
                            ) : (
                              <CheckIcon className="w-4 h-4 text-green-600" />
                            )}
                          </Button>
                          
                          <Button 
                            variant="outline" 
                            size="sm" 
                            className="h-8 px-3 border-red-200 hover:bg-red-50 transition-colors" 
                            onClick={() => openRejectDialog(consultant)}
                            disabled={validating !== null || rejecting !== null}
                            title={t('admin.pendingConsultants.fields.reject')}
                          >
                            {rejecting === consultant.id ? (
                              <div className="animate-spin h-4 w-4 border-2 border-red-600 border-t-transparent rounded-full"></div>
                            ) : (
                              <XIcon className="w-4 h-4 text-red-600" />
                            )}
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </Card>
        
        {/* Notification de succès */}
        {validatedId && (
          <div className="fixed bottom-4 right-4 bg-white p-6 shadow-2xl rounded-2xl border border-green-200 z-50 max-w-sm">
            <div className="flex items-start gap-4">
              <div className="bg-green-100 rounded-full p-2">
                <CheckIcon className="h-6 w-6 text-green-600" />
              </div>
              <div className="flex-1">
                <p className="text-green-700 font-semibold mb-2">{t('admin.pendingConsultants.validatedNotification')}</p>
                <div className="flex gap-2">
                  <Button 
                    size="sm"
                    onClick={() => navigate("/admin/consultants")}
                    className="bg-green-600 hover:bg-green-700 text-white"
                  >
                    {t('admin.pendingConsultants.validatedViewButton')}
                  </Button>
                  <Button 
                    size="sm"
                    variant="outline"
                    onClick={() => setValidatedId(null)}
                    className="border-green-200 text-green-600"
                  >
                    {t('admin.pendingConsultants.validatedCloseButton')}
                  </Button>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Dialogue de confirmation de rejet */}
      <AlertDialog open={rejectDialogOpen} onOpenChange={(open) => {
        if (!rejecting) {
          setRejectDialogOpen(open);
        }
      }}>
        <AlertDialogContent className="bg-white rounded-2xl">
          <AlertDialogHeader>
            <AlertDialogTitle className="text-xl font-bold text-gray-800 flex items-center gap-2">
              <AlertTriangleIcon className="h-6 w-6 text-red-500" />
              {t('admin.pendingConsultants.rejectDialog.title')}
            </AlertDialogTitle>
            <AlertDialogDescription className="text-gray-600">
              {t('admin.pendingConsultants.rejectDialog.description', { 
                name: `${selectedConsultant?.prenom || selectedConsultant?.firstName} ${selectedConsultant?.nom || selectedConsultant?.lastName}`
              })}
              <br /><br />
              <div className="bg-red-50 border border-red-200 rounded-lg p-3 mt-2">
                <p className="text-red-800 text-sm font-medium">{t('admin.pendingConsultants.rejectDialog.warning')}</p>
                <p className="text-red-700 text-sm mt-1">
                  {t('admin.pendingConsultants.rejectDialog.warningDetails')}
                </p>
              </div>
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter className="gap-3">
            <AlertDialogCancel 
              className="border-gray-300 text-gray-700 hover:bg-gray-50"
              disabled={rejecting !== null}
            >
              {t('admin.pendingConsultants.rejectDialog.cancelButton')}
            </AlertDialogCancel>
            <AlertDialogAction 
              onClick={handleReject}
              className="bg-red-600 hover:bg-red-700 text-white"
              disabled={rejecting !== null}
            >
              {rejecting ? (
                <div className="flex items-center gap-2">
                  <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-white"></div>
                  {t('admin.pendingConsultants.rejectDialog.rejecting')}
                </div>
              ) : (
                <>
                  <UserXIcon className="h-4 w-4 mr-2" />
                  {t('admin.pendingConsultants.rejectDialog.confirmButton')}
                </>
              )}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </AdminLayout>
  );
};

export default PendingConsultants;