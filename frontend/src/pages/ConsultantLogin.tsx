import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { toast } from "sonner";
import { HomeIcon, Globe, ChevronDown } from "lucide-react";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

const ConsultantLogin = () => {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();

  // Changement de langue
  const changeLanguage = (lng: string) => {
    i18n.changeLanguage(lng);
    localStorage.setItem("i18nextLng", lng);
  };

  // Dans la fonction handleSubmit de ConsultantLogin.tsx
  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsLoading(true);

    try {
      const response = await fetch("http://127.0.0.1:8000/api/consultant/login/", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ email, password }),
      });

      const data = await response.json();

      if (!response.ok) {
        // Vérifier si le compte n'est pas validé
        if (response.status === 403 && data.error && data.error.includes("attente de validation")) {
          toast.error(data.error || t("auth.consultantLogin.accountPending"));
          setIsLoading(false);
          return;
        }
        
        throw new Error(data.error || "Erreur lors de la connexion");
      }

      // Connexion réussie
      localStorage.setItem("userRole", "consultant");
      localStorage.setItem("consultantId", data.consultant_id.toString());
      toast.success(t("auth.consultantLogin.success"));
      navigate("/consultant/welcome");
    } catch (error) {
      console.error("Erreur:", error);
      toast.error(error instanceof Error ? error.message : t("auth.consultantLogin.loginButton"));
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-100">
      {/* Bouton retour à l'accueil */}
      <Button
        onClick={() => navigate("/")}
        variant="outline"
        className="absolute top-4 left-4 flex items-center gap-2"
      >
        <HomeIcon className="h-4 w-4" />
        {t("auth.consultantLogin.homeButton")}
      </Button>

      {/* Sélecteur de langue - compact */}
      <div className="absolute top-4 right-4">
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="sm" className="h-8 w-8 p-0 rounded-full hover:bg-gray-100">
              <Globe className="h-4 w-4 text-gray-600" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem onClick={() => changeLanguage('fr')} className="gap-2">
              <span>🇫🇷</span> {t('consultant.welcome.languageFrench')}
            </DropdownMenuItem>
            <DropdownMenuItem onClick={() => changeLanguage('en')} className="gap-2">
              <span>🇬🇧</span> {t('consultant.welcome.languageEnglish')}
            </DropdownMenuItem>
            <DropdownMenuItem onClick={() => changeLanguage('ar')} className="gap-2">
              <span>🇸🇦</span> {t('consultant.welcome.languageArabic')}
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>

      <Card className="w-full max-w-md shadow-lg">
        <CardHeader className="space-y-1">
          <div className="flex justify-center mb-4">
            <img 
              src="/lovable-uploads/c66ee083-bf5b-456a-b3a6-368225f4b25e.png" 
              alt="Richat Logo" 
              className="h-16 w-auto"
            />
          </div>
          <CardTitle className="text-2xl font-bold text-center">{t("auth.consultantLogin.title")}</CardTitle>
          <CardDescription className="text-center">
            {t("auth.consultantLogin.description")}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="email">{t("auth.consultantLogin.emailLabel")}</Label>
              <Input
                id="email"
                type="email"
                placeholder={t("auth.consultantLogin.emailPlaceholder")}
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <Label htmlFor="password">{t("auth.consultantLogin.passwordLabel")}</Label>
                <a
                  href="/consultant/forgot-password"
                  className="text-sm text-blue-600 hover:underline"
                >
                  {t("auth.consultantLogin.forgotPassword")}
                </a>
              </div>
              <Input
                id="password"
                type="password"
                placeholder={t("auth.consultantLogin.passwordPlaceholder")}
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </div>
            <Button
              type="submit"
              className="w-full bg-blue-600 hover:bg-blue-500"
              disabled={isLoading}
            >
              {isLoading ? t("auth.consultantLogin.loginLoading") : t("auth.consultantLogin.loginButton")}
            </Button>
          </form>
        </CardContent>
        <CardFooter>
          <p className="text-sm text-center w-full">
            {t("auth.consultantLogin.registerPrompt")} {" "}
            <a href="/consultant/register" className="text-blue-600 hover:underline">
              {t("auth.consultantLogin.registerLink")}
            </a>
          </p>
        </CardFooter>
      </Card>
    </div>
  );
};

export default ConsultantLogin;