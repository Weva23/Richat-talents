import React, { useState, useEffect } from "react";
import { useTranslation } from "react-i18next";
import axios from "axios";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { useToast } from "@/components/ui/use-toast";
import { 
  FolderIcon, 
  PlusIcon, 
  TrashIcon, 
  EditIcon,
} from "lucide-react";

const GEDCategories = () => {
  const { t } = useTranslation();
  const { toast } = useToast();
  
  const [categories, setCategories] = useState([]);
  const [isAddCategoryOpen, setIsAddCategoryOpen] = useState(false);
  const [isEditCategoryOpen, setIsEditCategoryOpen] = useState(false);
  const [currentCategory, setCurrentCategory] = useState(null);
  const [categoryForm, setCategoryForm] = useState({
    name: '',
    description: '',
  });
  
  const loadCategories = async () => {
    try {
      const response = await axios.get("http://localhost:8000/api/document-categories/");
      setCategories(response.data);
    } catch (error) {
      console.error("Erreur lors du chargement des catégories:", error);
      toast({
        title: t('admin.ged.categories.toast.error.title'),
        description: t('admin.ged.categories.toast.error.load'),
        variant: "destructive",
      });
    }
  };
  
  useEffect(() => {
    loadCategories();
  }, []);
  
  const openAddCategoryForm = () => {
    setCategoryForm({
      name: '',
      description: '',
    });
    setIsAddCategoryOpen(true);
  };
  
  const openEditCategoryForm = (category) => {
    setCurrentCategory(category);
    setCategoryForm({
      name: category.name,
      description: category.description || '',
    });
    setIsEditCategoryOpen(true);
  };
  
  const handleFormChange = (name, value) => {
    setCategoryForm({ ...categoryForm, [name]: value });
  };
  
  const addCategory = async () => {
    try {
      if (!categoryForm.name) {
        toast({
          title: t('admin.ged.categories.toast.error.title'),
          description: t('admin.ged.categories.addDialog.nameRequired'),
          variant: "destructive",
        });
        return;
      }
      
      await axios.post("http://localhost:8000/api/document-categories/", categoryForm);
      
      setIsAddCategoryOpen(false);
      loadCategories();
      
      toast({
        title: t('admin.ged.categories.toast.success.title'),
        description: t('admin.ged.categories.toast.success.add'),
      });
    } catch (error) {
      console.error("Erreur lors de l'ajout de la catégorie:", error);
      toast({
        title: t('admin.ged.categories.toast.error.title'),
        description: t('admin.ged.categories.toast.error.add'),
        variant: "destructive",
      });
    }
  };
  
  const updateCategory = async () => {
    try {
      if (!currentCategory) return;
      
      if (!categoryForm.name) {
        toast({
          title: t('admin.ged.categories.toast.error.title'),
          description: t('admin.ged.categories.editDialog.nameRequired'),
          variant: "destructive",
        });
        return;
      }
      
      await axios.put(`http://localhost:8000/api/document-categories/${currentCategory.id}/`, categoryForm);
      
      setIsEditCategoryOpen(false);
      loadCategories();
      
      toast({
        title: t('admin.ged.categories.toast.success.title'),
        description: t('admin.ged.categories.toast.success.update'),
      });
    } catch (error) {
      console.error("Erreur lors de la mise à jour de la catégorie:", error);
      toast({
        title: t('admin.ged.categories.toast.error.title'),
        description: t('admin.ged.categories.toast.error.update'),
        variant: "destructive",
      });
    }
  };
  
  const deleteCategory = async (categoryId) => {
    if (!confirm(t('admin.ged.categories.delete.confirm'))) {
      return;
    }
    
    try {
      await axios.delete(`http://localhost:8000/api/document-categories/${categoryId}/`);
      loadCategories();
      
      toast({
        title: t('admin.ged.categories.toast.success.title'),
        description: t('admin.ged.categories.toast.success.delete'),
      });
    } catch (error) {
      console.error("Erreur lors de la suppression de la catégorie:", error);
      toast({
        title: t('admin.ged.categories.toast.error.title'),
        description: t('admin.ged.categories.toast.error.delete'),
        variant: "destructive",
      });
    }
  };
  
  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-xl font-semibold">{t('admin.ged.categories.title')}</h2>
        <Button onClick={openAddCategoryForm} className="bg-blue-600">
          <PlusIcon className="h-4 w-4 mr-2" />
          {t('admin.ged.categories.addButton')}
        </Button>
      </div>
      
      <Card>
        <CardHeader>
          <CardTitle>{t('admin.ged.categories.listTitle')}</CardTitle>
          <CardDescription>
            {t('admin.ged.categories.listDescription')}
          </CardDescription>
        </CardHeader>
        
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('admin.ged.categories.table.name')}</TableHead>
                <TableHead>{t('admin.ged.categories.table.description')}</TableHead>
                <TableHead>{t('admin.ged.categories.table.documents')}</TableHead>
                <TableHead className="text-right">{t('admin.ged.categories.table.actions')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {categories.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={4} className="text-center py-8 text-gray-500">
                    {t('admin.ged.categories.empty')}
                  </TableCell>
                </TableRow>
              ) : (
                categories.map((category) => (
                  <TableRow key={category.id}>
                    <TableCell className="font-medium">
                      <div className="flex items-center space-x-2">
                        <FolderIcon className="h-5 w-5 text-blue-500" />
                        <span>{category.name}</span>
                      </div>
                    </TableCell>
                    <TableCell>
                      {category.description || <span className="text-gray-400">-</span>}
                    </TableCell>
                    <TableCell>{category.document_count}</TableCell>
                    <TableCell className="text-right">
                      <div className="flex justify-end gap-2">
                        <Button
                          variant="ghost"
                          size="icon"
                          onClick={() => openEditCategoryForm(category)}
                          title={t('admin.ged.categories.edit')}
                        >
                          <EditIcon className="h-4 w-4" />
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon"
                          onClick={() => deleteCategory(category.id)}
                          title={t('admin.ged.categories.delete')}
                        >
                          <TrashIcon className="h-4 w-4" />
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
      
      {/* Modal d'ajout de catégorie */}
      <Dialog open={isAddCategoryOpen} onOpenChange={setIsAddCategoryOpen}>
        <DialogContent className="sm:max-w-[500px]">
          <DialogHeader>
            <DialogTitle>{t('admin.ged.categories.addDialog.title')}</DialogTitle>
            <DialogDescription>
              {t('admin.ged.categories.addDialog.description')}
            </DialogDescription>
          </DialogHeader>
          
          <div className="grid gap-4 py-4">
            <div className="grid grid-cols-4 items-center gap-4">
              <Label htmlFor="name" className="text-right">
                {t('admin.ged.categories.addDialog.nameLabel')}
              </Label>
              <Input
                id="name"
                value={categoryForm.name}
                onChange={(e) => handleFormChange("name", e.target.value)}
                className="col-span-3"
              />
            </div>
            
            <div className="grid grid-cols-4 items-center gap-4">
              <Label htmlFor="description" className="text-right">
                {t('admin.ged.categories.addDialog.descriptionLabel')}
              </Label>
              <Textarea
                id="description"
                value={categoryForm.description}
                onChange={(e) => handleFormChange("description", e.target.value)}
                className="col-span-3"
              />
            </div>
          </div>
          
          <DialogFooter>
            <Button variant="outline" onClick={() => setIsAddCategoryOpen(false)}>
              {t('admin.ged.categories.addDialog.cancel')}
            </Button>
            <Button onClick={addCategory}>{t('admin.ged.categories.addDialog.add')}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      
      {/* Modal de modification de catégorie */}
      <Dialog open={isEditCategoryOpen} onOpenChange={setIsEditCategoryOpen}>
        <DialogContent className="sm:max-w-[500px]">
          <DialogHeader>
            <DialogTitle>{t('admin.ged.categories.editDialog.title')}</DialogTitle>
            <DialogDescription>
              {t('admin.ged.categories.editDialog.description')}
            </DialogDescription>
          </DialogHeader>
          
          <div className="grid gap-4 py-4">
            <div className="grid grid-cols-4 items-center gap-4">
              <Label htmlFor="edit-name" className="text-right">
                {t('admin.ged.categories.editDialog.nameLabel')}
              </Label>
              <Input
                id="edit-name"
                value={categoryForm.name}
                onChange={(e) => handleFormChange("name", e.target.value)}
                className="col-span-3"
              />
            </div>
            
            <div className="grid grid-cols-4 items-center gap-4">
              <Label htmlFor="edit-description" className="text-right">
                {t('admin.ged.categories.editDialog.descriptionLabel')}
              </Label>
              <Textarea
                id="edit-description"
                value={categoryForm.description}
                onChange={(e) => handleFormChange("description", e.target.value)}
                className="col-span-3"
              />
            </div>
          </div>
          
          <DialogFooter>
            <Button variant="outline" onClick={() => setIsEditCategoryOpen(false)}>
              {t('admin.ged.categories.editDialog.cancel')}
            </Button>
            <Button onClick={updateCategory}>{t('admin.ged.categories.editDialog.update')}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
};

export default GEDCategories;