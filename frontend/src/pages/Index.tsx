import React from "react";
import { Button } from "@/components/ui/button";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { UserIcon, Users, BriefcaseIcon } from "lucide-react";

const Index = () => {
  const { t } = useTranslation();
  const navigate = useNavigate();

  return (
    <div className="min-h-screen flex flex-col bg-gradient-to-br from-blue-50 to-white">
      <header className="bg-white shadow-sm border-b">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 flex items-center justify-between">
          <div>
            <h1 className="text-3xl font-bold text-blue-900">{t("public.index.title")}</h1>
            <p className="text-blue-600 mt-1">{t("public.index.subtitle")}</p>
          </div>
          <img src="/lovable-uploads/c66ee083-bf5b-456a-b3a6-368225f4b25e.png" alt="Richat Logo" className="h-16 w-auto" />
        </div>
      </header>

      <main className="flex-1">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12">
          <div className="text-center mb-12">
            <h2 className="text-2xl font-semibold text-gray-900 mb-4">
              {t("public.index.heroTitle")}
            </h2>
            <p className="text-gray-600 max-w-3xl mx-auto">
              {t("public.index.heroDescription")}
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-8 mt-12">
            <div className="bg-white p-8 rounded-lg shadow-md hover:shadow-lg transition-shadow">
              <div className="p-4 rounded-full bg-blue-50 w-16 h-16 flex items-center justify-center mb-4">
                <UserIcon className="h-8 w-8 text-blue-600" />
              </div>
              <h3 className="font-semibold text-xl mb-2 text-gray-900">{t("public.index.adminSpaceTitle")}</h3>
              <p className="text-gray-600 mb-6">
                {t("public.index.adminSpaceDesc")}
              </p>
              <Button
                onClick={() => navigate("/login")}
                className="w-full bg-gradient-to-r from-blue-600 to-blue-700 hover:from-blue-700 hover:to-blue-800 text-white"
              >
                {t("public.index.adminLoginButton")}
              </Button>
            </div>

            <div className="bg-white p-8 rounded-lg shadow-md hover:shadow-lg transition-shadow">
              <div className="p-4 rounded-full bg-blue-50 w-16 h-16 flex items-center justify-center mb-4">
                <Users className="h-8 w-8 text-blue-600" />
              </div>
              <h3 className="font-semibold text-xl mb-2 text-gray-900">{t("public.index.consultantSpaceTitle")}</h3>
              <p className="text-gray-600 mb-6">
                {t("public.index.consultantSpaceDesc")}
              </p>
              <Button
                onClick={() => navigate("/consultant/login")}
                className="w-full bg-gradient-to-r from-blue-600 to-blue-700 hover:from-blue-700 hover:to-blue-800 text-white"
              >
                {t("public.index.consultantLoginButton")}
              </Button>
            </div>

            <div className="bg-white p-8 rounded-lg shadow-md hover:shadow-lg transition-shadow">
              <div className="p-4 rounded-full bg-blue-50 w-16 h-16 flex items-center justify-center mb-4">
                <BriefcaseIcon className="h-8 w-8 text-blue-600" />
              </div>
              <h3 className="font-semibold text-xl mb-2 text-gray-900">{t("public.index.registerTitle")}</h3>
              <p className="text-gray-600 mb-6">
                {t("public.index.registerDesc")}
              </p>
              <Button
                onClick={() => navigate("/consultant/register")}
                className="w-full bg-gradient-to-r from-blue-600 to-blue-700 hover:from-blue-700 hover:to-blue-800 text-white"
              >
                {t("public.index.registerButton")}
              </Button>
            </div>
          </div>


        </div>
      </main>

      <footer className="bg-white border-t py-8">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="flex flex-col items-center justify-center">
            <img src="/lovable-uploads/c66ee083-bf5b-456a-b3a6-368225f4b25e.png" alt="Richat Logo" className="h-10 w-auto mb-4" />
            <p className="text-center text-gray-500">
              {t("public.index.footerCopy", { year: new Date().getFullYear() })}
            </p>
          </div>
        </div>
      </footer>
    </div>
  );
};

export default Index;