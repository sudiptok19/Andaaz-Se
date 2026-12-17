import { createBrowserRouter } from 'react-router'
import { Layout } from './Layout'
import { HomePage } from '../pages/HomePage'
import { NewRecipePage } from '../pages/NewRecipePage'
import { ProcessingPage } from '../pages/ProcessingPage'
import { RecipePage } from '../pages/RecipePage'
import { LibraryPage } from '../pages/LibraryPage'
import { NotFoundPage } from '../pages/NotFoundPage'

export const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: '/', element: <HomePage /> },
      { path: '/new', element: <NewRecipePage /> },
      { path: '/processing/:jobId', element: <ProcessingPage /> },
      { path: '/recipes/:recipeId', element: <RecipePage /> },
      { path: '/library', element: <LibraryPage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
])
