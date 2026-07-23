import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Outlet } from "react-router-dom";
import AdminLayout from "@/components/admin/AdminLayout";

const GED = () => {
  const { t } = useTranslation();
  const [hasError, setHasError] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");

  useEffect(() => {
    const handleError = (error: ErrorEvent) => {
      console.error("Erreur capturée :", error);
      setHasError(true);
      setErrorMessage(error.message);
    };

    window.addEventListener('error', handleError);
    
    return () => {
      window.removeEventListener('error', handleError);
    };
  }, []);

  if (hasError) {
    return (
      <AdminLayout>
        <div className="p-6 bg-red-100 text-red-800 rounded-lg">
          <h2 className="text-xl font-bold mb-4">{t('admin.ged.error.title')}</h2>
          <p>{errorMessage}</p>
        </div>
      </AdminLayout>
    );
  }

  try {
    return (
      <AdminLayout>
        <div className="space-y-6">
          <div className="flex items-center justify-between">
            <h1 className="text-2xl font-bold">{t('admin.ged.title')}</h1>
          </div>
          
          <Outlet />
        </div>
      </AdminLayout>
    );
  } catch (error) {
    console.error("Erreur lors du rendu:", error);
    return (
      <AdminLayout>
        <div className="p-6 bg-red-100 text-red-800 rounded-lg">
          <h2 className="text-xl font-bold mb-4">{t('admin.ged.error.render')}</h2>
          <p>{error instanceof Error ? error.message : String(error)}</p>
        </div>
      </AdminLayout>
    );
  }
};

export default GED;