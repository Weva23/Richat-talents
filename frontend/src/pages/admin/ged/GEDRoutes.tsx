// GEDRoutes.tsx
import React from "react";
import { useTranslation } from "react-i18next";
import { Routes, Route, Navigate } from "react-router-dom";
import GED from "./GED";
import GEDDocuments from "./GEDDocuments";
import GEDCategories from "./GEDCategories";
import GEDAppelOffreDetail from "./GEDAppelOffreDetail";

const GEDRoutes = () => {
  const { t } = useTranslation();
  
  return (
    <Routes>
      <Route path="/" element={<GED />}>
        <Route index element={<GEDDocuments />} />
        <Route path="documents" element={<GEDDocuments />} />
        <Route path="categories" element={<GEDCategories />} />
        <Route path="appel-offre/:id" element={<GEDAppelOffreDetail />} />
        <Route path="search" element={<div>{t('admin.ged.routes.search')}</div>} />
        <Route path="import" element={<div>{t('admin.ged.routes.import')}</div>} />
        <Route path="stats" element={<div>{t('admin.ged.routes.stats')}</div>} />
        <Route path="settings" element={<div>{t('admin.ged.routes.settings')}</div>} />
        <Route path="*" element={<Navigate to="/admin/ged" replace />} />
      </Route>
    </Routes>
  );
};

export default GEDRoutes;