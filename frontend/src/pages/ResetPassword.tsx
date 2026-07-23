import React, { useState, useEffect } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { toast } from "sonner";
import { LockIcon, ShieldIcon, ArrowLeftIcon, CheckCircleIcon, XCircleIcon, EyeIcon, EyeOffIcon } from "lucide-react";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";

const ResetPassword = () => {
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [isValidating, setIsValidating] = useState(true);
  const [isTokenValid, setIsTokenValid] = useState(false);
  const [userEmail, setUserEmail] = useState("");
  const [validationError, setValidationError] = useState("");
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { uid, token } = useParams<{ uid: string; token: string }>();

  // Validation du mot de passe
  const validatePassword = (password: string) => {
    const errors = [];
    if (password.length < 8) errors.push(t("auth.resetPassword.passwordRuleLength"));
    if (!/[A-Z]/.test(password)) errors.push(t("auth.resetPassword.passwordRuleUpper"));
    if (!/[a-z]/.test(password)) errors.push(t("auth.resetPassword.passwordRuleLower"));
    if (!/[0-9]/.test(password)) errors.push(t("auth.resetPassword.passwordRuleDigit"));
    return errors;
  };

  // Valider le token au chargement de la page
  useEffect(() => {
    const validateToken = async () => {
      if (!uid || !token) {
        console.error("❌ Paramètres manquants - UID:", uid, "Token:", !!token);
        setValidationError(t("auth.resetPassword.validationError"));
        setIsValidating(false);
        return;
      }

      console.log("🔍 Validation du token - UID:", uid, "Token (longueur):", token.length);
      console.log("🌐 URL complète:", window.location.href);

      try {
        const response = await fetch(`${API_BASE_URL}/api/password-reset/validate/`, {
          method: "POST",
          headers: { 
            "Content-Type": "application/json",
            "Origin": window.location.origin
          },
          credentials: 'include',
          body: JSON.stringify({ uid, token }),
        });

        const data = await response.json();
        console.log("📨 Réponse de validation:", data);

        if (response.ok && data.valid) {
          setIsTokenValid(true);
          setUserEmail(data.user_email || "");
          console.log("✅ Token validé avec succès pour", data.user_email);
          toast.success(t("auth.resetPassword.validatingTitle"));
        } else {
          console.error("❌ Token invalide:", data.error);
          setValidationError(data.error || t("auth.resetPassword.validationError"));
          toast.error(data.error || t("auth.resetPassword.validationError"));
        }
      } catch (error) {
        console.error("💥 Erreur lors de la validation:", error);
        setValidationError(t("auth.resetPassword.connectionError"));
        toast.error(t("auth.resetPassword.connectionError"));
      } finally {
        setIsValidating(false);
      }
    };

    validateToken();
  }, [uid, token]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    // Validations côté client
    if (password !== confirmPassword) {
      toast.error(t("auth.resetPassword.passwordMismatch"));
      return;
    }

    const passwordErrors = validatePassword(password);
    if (passwordErrors.length > 0) {
      toast.error(`${t("auth.resetPassword.invalidPassword")}: ${passwordErrors.join(", ")}`);
      return;
    }

    setIsLoading(true);

    try {
      console.log("🔄 Envoi de la demande de réinitialisation");
      console.log("📋 UID:", uid, "Token (longueur):", token?.length);
      
      const response = await fetch(`${API_BASE_URL}/api/password-reset/reset/`, {
        method: "POST",
        headers: { 
          "Content-Type": "application/json",
          "Origin": window.location.origin
        },
        credentials: 'include',
        body: JSON.stringify({
          uid,
          token,
          new_password: password,
        }),
      });

      const data = await response.json();
      console.log("📨 Réponse reçue:", data);

      if (response.ok && data.success) {
        console.log("✅ Mot de passe réinitialisé avec succès");
        toast.success(t("auth.resetPassword.successRedirect"));
        
        // Redirection avec délai pour laisser voir le message
        setTimeout(() => {
          navigate("/consultant/login", { 
            state: { 
              message: t("auth.resetPassword.successMessageRedirect"),
              email: userEmail 
            }
          });
        }, 2000);
      } else {
        console.error("❌ Erreur de réinitialisation:", data.error);
        toast.error(data.error || t("auth.resetPassword.resetError"));
      }
    } catch (error) {
      console.error("💥 Erreur lors de la réinitialisation:", error);
      toast.error(t("auth.resetPassword.genericError"));
    } finally {
      setIsLoading(false);
    }
  };

  // Affichage pendant la validation du token
  if (isValidating) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gray-100">
        <Card className="w-full max-w-md shadow-lg">
          <CardHeader className="space-y-1">
            <div className="flex justify-center mb-2">
              <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-blue-600"></div>
            </div>
            <CardTitle className="text-center">{t("auth.resetPassword.validatingTitle")}</CardTitle>
            <CardDescription className="text-center">
              {t("auth.resetPassword.validatingDescription")}
            </CardDescription>
          </CardHeader>
        </Card>
      </div>
    );
  }

  // Affichage du formulaire de réinitialisation si token valide
  if (isTokenValid) {
    const passwordErrors = validatePassword(password);
    const isPasswordValid = password.length >= 8 && passwordErrors.length === 0;
    const doPasswordsMatch = password === confirmPassword && confirmPassword.length > 0;

    return (
      <div className="min-h-screen flex items-center justify-center bg-gray-100">
        <Card className="w-full max-w-md shadow-lg">
          <CardHeader className="space-y-1">
            <div className="flex justify-center mb-2">
              <ShieldIcon className="h-8 w-8 text-blue-600" />
            </div>
            <CardTitle className="text-2xl font-bold text-center">
              {t("auth.resetPassword.title")}
            </CardTitle>
            <CardDescription className="text-center">
              {userEmail ? (
                <span>{t("auth.resetPassword.accountLabel")} <span className="font-medium text-blue-600">{userEmail}</span></span>
              ) : (
                t("auth.resetPassword.invalidPassword")
              )}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="space-y-2">
                <Label htmlFor="password">{t("auth.resetPassword.newPasswordLabel")}</Label>
                <div className="relative">
                  <LockIcon className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500 h-4 w-4" />
                  <Input
                    id="password"
                    type={showPassword ? "text" : "password"}
                    className="pl-10 pr-10"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    required
                  />
                  <button
                    type="button"
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-500 hover:text-gray-700"
                    onClick={() => setShowPassword(!showPassword)}
                  >
                    {showPassword ? <EyeOffIcon className="h-4 w-4" /> : <EyeIcon className="h-4 w-4" />}
                  </button>
                </div>
                
                {/* Indicateurs de sécurité du mot de passe */}
                {password && (
                  <div className="space-y-1">
                    <div className="flex items-center gap-2 text-xs">
                      {password.length >= 8 ? (
                        <CheckCircleIcon className="h-3 w-3 text-green-500" />
                      ) : (
                        <XCircleIcon className="h-3 w-3 text-red-500" />
                      )}
                      <span className={password.length >= 8 ? "text-green-600" : "text-red-600"}>
                        {t("auth.resetPassword.passwordRuleLength")}
                      </span>
                    </div>
                    <div className="flex items-center gap-2 text-xs">
                      {/[A-Z]/.test(password) ? (
                        <CheckCircleIcon className="h-3 w-3 text-green-500" />
                      ) : (
                        <XCircleIcon className="h-3 w-3 text-red-500" />
                      )}
                      <span className={/[A-Z]/.test(password) ? "text-green-600" : "text-red-600"}>
                        {t("auth.resetPassword.passwordRuleUpper")}
                      </span>
                    </div>
                    <div className="flex items-center gap-2 text-xs">
                      {/[0-9]/.test(password) ? (
                        <CheckCircleIcon className="h-3 w-3 text-green-500" />
                      ) : (
                        <XCircleIcon className="h-3 w-3 text-red-500" />
                      )}
                      <span className={/[0-9]/.test(password) ? "text-green-600" : "text-red-600"}>
                        {t("auth.resetPassword.passwordRuleDigit")}
                      </span>
                    </div>
                  </div>
                )}
              </div>
              
              <div className="space-y-2">
                <Label htmlFor="confirm-password">{t("auth.resetPassword.confirmPasswordLabel")}</Label>
                <div className="relative">
                  <LockIcon className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500 h-4 w-4" />
                  <Input
                    id="confirm-password"
                    type={showConfirmPassword ? "text" : "password"}
                    className="pl-10 pr-10"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    required
                  />
                  <button
                    type="button"
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-500 hover:text-gray-700"
                    onClick={() => setShowConfirmPassword(!showConfirmPassword)}
                  >
                    {showConfirmPassword ? <EyeOffIcon className="h-4 w-4" /> : <EyeIcon className="h-4 w-4" />}
                  </button>
                </div>
                
                {/* Indicateur de correspondance */}
                {confirmPassword && (
                  <div className="flex items-center gap-2 text-xs">
                    {doPasswordsMatch ? (
                      <CheckCircleIcon className="h-3 w-3 text-green-500" />
                    ) : (
                      <XCircleIcon className="h-3 w-3 text-red-500" />
                    )}
                    <span className={doPasswordsMatch ? "text-green-600" : "text-red-600"}>
                      {doPasswordsMatch ? t("auth.resetPassword.passwordsMatch") : t("auth.resetPassword.passwordsDoNotMatch")}
                    </span>
                  </div>
                )}
              </div>
              
              <Button
                type="submit"
                className="w-full bg-blue-600 hover:bg-blue-500"
                disabled={isLoading || !isPasswordValid || !doPasswordsMatch}
              >
                {isLoading ? (
                  <div className="flex items-center gap-2">
                    <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-white"></div>
                    {t("auth.resetPassword.resetting")}
                  </div>
                ) : (
                  t("auth.resetPassword.submitButton")
                )}
              </Button>
            </form>
          </CardContent>
          <CardFooter className="flex justify-center">
            <Button
              variant="link"
              onClick={() => navigate("/consultant/login")}
              className="flex items-center gap-2"
            >
              <ArrowLeftIcon className="h-4 w-4" />
              {t("auth.resetPassword.returnToLogin")}
            </Button>
          </CardFooter>
        </Card>
      </div>
    );
  }

  // Affichage en cas de token invalide
  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-100">
      <Card className="w-full max-w-md shadow-lg">
        <CardHeader className="space-y-1">
          <div className="flex justify-center mb-2">
            <XCircleIcon className="h-8 w-8 text-red-500" />
          </div>
          <CardTitle className="text-center text-red-600">{t("auth.resetPassword.invalidLinkTitle")}</CardTitle>
          <CardDescription className="text-center">
            {validationError || t("auth.resetPassword.validationError")}
          </CardDescription>
        </CardHeader>
        <CardContent className="text-center py-6 space-y-4">
          <p className="text-gray-600">
            {t("auth.resetPassword.retryRequest")}
          </p>
          <div className="space-y-2">
            <Button 
              onClick={() => navigate("/consultant/forgot-password")}
              className="w-full bg-blue-600 hover:bg-blue-500"
            >
              {t("auth.resetPassword.newRequestButton")}
            </Button>
            <Button 
              variant="outline"
              onClick={() => navigate("/consultant/login")}
              className="w-full"
            >
              {t("auth.resetPassword.returnToLogin")}
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
};

export default ResetPassword;